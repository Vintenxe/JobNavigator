"""Cover letters: text is printed as text, and plain letters render as they always did."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api import routes_cover_letters as cl
from backend.api.routes_resumes import template_paths

GOLDEN = json.loads((Path(__file__).parent / "fixtures" / "letter_golden.json").read_text(encoding="utf-8"))
TEMPLATES = sorted(template_paths(cl.TEMPLATES_DIR))


@pytest.mark.parametrize("case", sorted(GOLDEN["sha256"]))
def test_plain_text_renders_as_before(case):
    template, document, paper = case.split("/")
    html = cl._render_html(GOLDEN["documents"][document], template, paper)
    assert hashlib.sha256(html.encode()).hexdigest() == GOLDEN["sha256"][case]


@pytest.mark.parametrize("template", TEMPLATES)
def test_markup_in_any_field_is_text(template):
    evil = "<img src=x onerror=1>R&D"
    html = cl._render_html({
        "header": {"name": evil, "contact_items": [{"text": evil, "url": 'https://x.example/"><script>'}, {"text": evil}]},
        "recipient": {"company": evil, "manager": evil, "address": evil}, "date": evil, "greeting": evil,
        "body_paragraphs": [f"**{evil}**"], "closing": evil, "signature": evil}, template, "letter")
    assert "<img" not in html and "<script>" not in html
    assert html.count("&lt;img src=x onerror=1&gt;R&amp;D") >= 9
    assert "<b>&lt;img" in html                       # bold still works, once escaped
    assert "&amp;lt;" not in html                     # and nothing is escaped twice


@pytest.mark.parametrize("data", [
    None, {"header": None}, {"header": "Dana"}, {"header": {"name": None, "contact_items": None}},
    {"body_paragraphs": "One text"}, {"body_paragraphs": [None, 5, "x"]}, {"body_paragraphs": {"a": 1}},
    {"recipient": None, "date": None, "greeting": 3}, {"page_format": "x", "fonts": "y"},
])
def test_odd_shapes_render(data):
    html = cl._render_html(data, "inter", "letter")
    assert "</html>" in html and ">None<" not in html
    if data and data.get("body_paragraphs") == "One text":
        assert "<p>One text</p>" in html


@pytest.mark.asyncio
@pytest.mark.parametrize("header", [None, "Dana", {"name": None, "contact_items": None}, {}])
async def test_a_resume_without_a_header_still_gets_a_letter(test_db, monkeypatch, header):
    from backend.models.db import CoverLetter, Job, Resume
    job = Job(external_id="1", company="Acme", title="Dev", url="https://x.example", description="Build things")
    resume = Resume(name="R", json_data={"header": header, "summary": "Builder"})
    test_db.add_all([job, resume])
    test_db.commit()

    async def write(*a):
        return {"greeting": "Dear Acme,", "body_paragraphs": ["Hi"], "closing": "Best,", "signature": ""}

    class Track:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return SimpleNamespace(record=lambda x: None)
        async def __aexit__(self, *a): return False

    await cl._generate_inner(str(resume.id), str(job.id), None, "standard", None, None, lambda db, v: ("v", "i"), write, Track)
    letter = test_db.query(CoverLetter).one()
    assert letter.json_data["header"] == {"name": "", "contact_items": []} and letter.json_data["signature"] == ""


@pytest.mark.asyncio
async def test_the_email_reader_logs_no_model_reply(test_db, monkeypatch, caplog):
    from backend.email_monitor import response_parser
    from backend.models.db import Setting
    test_db.add_all([Setting(key="email_llm_enabled", value="true"), Setting(key="email_llm_prompt", value="{body}")])
    test_db.commit()
    for reply in ("Dana was invited, no JSON", '{"status": "interview", "confidence": "Dana"}'):
        async def answer(*a, **k):
            return {"text": reply, "usage": {}}
        monkeypatch.setattr("backend.analyzer.llm_client.call_email_llm", answer)
        assert await response_parser.classify_email_llm("a@b.example", "s", "b", []) is None
    assert "Dana" not in caplog.text and "characters" in caplog.text
