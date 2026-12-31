"""Every template and the Word export print the same sections, in the user's order, and nothing
hidden. Text is printed as typed. The last tests render real PDFs and skip without a browser."""
import copy
import html as html_lib
import io
import re
import uuid

import docx
import pytest

from backend.api import routes_resumes as rr
from backend.models.db import Resume
from backend.tests.r4_support import client  # noqa: F401
from backend.tests.test_resume_document import CERTS, GOLDEN, document

TEMPLATES = sorted(GOLDEN["bodies"])
NASTY = '<b>Tom</b> & "Jerry\'s" AT&T &amp; 5 < 6 Žofia 渡辺 Дана ½ – €'


def body(data, template):
    page = rr._render_html(copy.deepcopy(data), template, "letter")
    return page[page.index("<body>"):]


def visible(page):
    page = re.sub(r"<!--.*?-->", " ", page, flags=re.S)
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", page))).strip()


def order(text, *marks):
    places = [text.find(m) for m in marks]
    assert -1 not in places, dict(zip(marks, places))
    assert places == sorted(places), dict(zip(marks, places))




# ── a résumé without a layout ────────────────────────────────────────────────

def test_the_golden_file_covers_every_public_template():
    assert set(TEMPLATES) <= set(rr.template_paths(rr.TEMPLATES_DIR))
    assert len(TEMPLATES) == 8


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("name", GOLDEN["documents"])
def test_a_legacy_resume_renders_the_same_html(template, name):
    assert body(GOLDEN["documents"][name], template) == GOLDEN["bodies"][template][name]


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("drop", ["date", "dates"])
def test_role_dates_print_whichever_key_holds_them(template, drop):
    """Four templates read `dates`, the editor writes `date`: typed dates never printed there."""
    data = copy.deepcopy(GOLDEN["documents"]["full"])
    for role in data["experience"]:
        del role[drop]
    assert body(data, template) == GOLDEN["bodies"][template]["full"]


# ── order, labels, hidden and custom sections ────────────────────────────────

@pytest.mark.parametrize("template", TEMPLATES)
def test_every_template_follows_the_layout(template):
    text = visible(body(document(), template))
    order(text, "Core skills", "Kafka", "Experience", "Northwind Traders", "Built the ledger export", "Certifications",
          "Cloud Practitioner", "Renewed twice", "Score 920", "First-aid certificate", "A closing note",
          "Summary", "Engineer with 9 years", "Projects", "Tally", "Publications", "Conference talk")
    for detail in ("Example Cloud", "2023", "Online"):
        assert detail in text
    for secret in ("HIDDEN", "SUGGESTED", "University of Porto", "Education", "Tailored"):
        assert secret not in text


def test_the_word_export_follows_the_layout():
    out = docx.Document(io.BytesIO(rr._build_docx(document(), "letter")))
    paragraphs = [p.text for p in out.paragraphs]
    assert [p.text for p in out.paragraphs if p.style.name == "Heading 2"] == [
        "Core skills", "Experience", "Certifications", "Summary", "Projects", "Publications"]
    order("\n".join(paragraphs), "Core skills", "Kafka", "Senior Engineer at Northwind Traders", "Certifications",
          "Cloud Practitioner\t2023", "Example Cloud | Online", "Renewed twice", "Score 920", "A closing note",
          "Engineer with 9 years", "Tally", "Conference talk")
    assert not re.search("HIDDEN|SUGGESTED|University of Porto", "\n".join(paragraphs))


@pytest.mark.parametrize("template", TEMPLATES)
def test_a_first_summary_keeps_its_place_and_a_named_one_gets_a_heading(template):
    doc = copy.deepcopy(GOLDEN["documents"]["full"])
    doc["section_layout"] = [{"id": "summary", "label": "Profile"}]
    named = body(doc, template)
    assert "Profile" in visible(named)
    doc["section_layout"] = [{"id": "summary"}]
    assert body(doc, template) == GOLDEN["bodies"][template]["full"]


@pytest.mark.parametrize("template", TEMPLATES)
def test_a_resume_with_every_section_hidden_prints_only_the_header(template):
    doc = document()
    doc["section_layout"] = [{"id": s, "hidden": True} for s in
                             ("summary", "experience", "skills", "education", "projects", "publications", CERTS, "custom:secret001")]
    page = body(doc, template)
    assert 'class="section"' not in page
    assert "Dana Okonkwo" in page


@pytest.mark.parametrize("template", TEMPLATES)
def test_blank_sections_and_a_custom_section_without_a_title_print_no_empty_heading(template):
    page = body({"header": {"name": "D"}, "experience": [{"title": "", "bullets": []}], "custom_sections": [
        {"id": CERTS, "title": "", "items": [{"id": "a", "type": "text", "text": "Loose note"}]}]}, template)
    assert "Loose note" in page and 'class="section-title"' not in page


def test_a_template_without_sections_never_gets_hidden_content(tmp_path, monkeypatch):
    """A personal template from before the layout keeps its own order, and is reported as such."""
    for name, source in (("mine", "{{ header.name }}|{{ summary }}|{{ education }}|{{ custom_sections }}"),
                         ("new", "{%- for s in sections %}{{ s.label }}{% endfor %}")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "template.html.j2").write_text(source, encoding="utf-8")
    monkeypatch.setattr(rr, "TEMPLATES_DIR", tmp_path)
    assert {t["id"]: t["supports_sections"] for t in rr._discover_templates()} == {"mine": False, "new": True}
    page = rr._render_html(document(), "mine", "letter")
    assert "Engineer with 9 years" in page
    assert "University of Porto" not in page and "HIDDEN" not in page


def test_the_api_reports_section_support(client):
    rows = client.get("/api/resumes/templates").json()
    assert {r["id"]: r["supports_sections"] for r in rows if r["id"] in TEMPLATES} == dict.fromkeys(TEMPLATES, True)


@pytest.mark.parametrize("template", TEMPLATES)
def test_a_template_still_renders_with_the_old_variables_only(template):
    """The variables CONTRIBUTING.md lists, without `sections`: the built-in order."""
    from jinja2 import Environment, FileSystemLoader
    env = Environment(loader=FileSystemLoader(str(rr.TEMPLATES_DIR / template)))
    env.filters["bold"] = lambda text: text
    page = env.get_template("template.html.j2").render(**GOLDEN["documents"]["full"], page_format="letter", fonts={})
    order(visible(page[page.index("<body>"):]), "Engineer with 9 years", "Northwind Traders", "Languages:" if template != "helvetica"
          else "Languages", "University of Porto", "Tally", "Conference talk")


def test_resume_keys_cannot_replace_the_renderers_own_variables():
    page = rr._render_html({"summary": "S", "page_format": "a4", "fonts": "x", "fonts_base": "x", "sections": [], "self": 1},
                           "inter", "letter")
    assert "size: letter" in page and ">S<" in page


# ── text is text ─────────────────────────────────────────────────────────────

def nasty():
    return {
        "header": {"name": NASTY, "title": NASTY, "contact_items": [
            {"text": NASTY, "url": 'https://x.example/?a=1&b="onload="x'}, {"text": NASTY}, {"text": "mail", "url": "mailto:a@b.c"}]},
        "summary": NASTY,
        "experience": [{"company": NASTY, "title": NASTY, "location": NASTY, "date": NASTY, "description": NASTY,
                        "bullets": [NASTY + " **really**"]}],
        "skills": {NASTY: NASTY}, "education": [{"school": NASTY, "location": NASTY, "degree": NASTY}],
        "projects": [{"name": NASTY, "url": "https://p.example/?a=1&b=2", "description": NASTY, "bullets": [NASTY]}],
        "publications": [{"title": NASTY, "description": NASTY, "bullets": [NASTY]}],
        "section_layout": [{"id": "summary", "label": NASTY}, {"id": CERTS}],
        "custom_sections": [{"id": CERTS, "title": NASTY, "items": [
            {"id": "a", "type": "text", "text": NASTY}, {"id": "b", "type": "bullets", "bullets": [NASTY]},
            {"id": "c", "type": "entry", "title": NASTY, "subtitle": NASTY, "date": NASTY, "location": NASTY,
             "description": NASTY, "bullets": [NASTY]}]}],
    }


@pytest.mark.parametrize("template", TEMPLATES)
def test_all_text_prints_as_it_was_typed(template):
    """Markup and entities in a résumé are its text: `<b>` and `&amp;` print as those characters."""
    page = body(nasty(), template)
    assert "<b>Tom" not in page and "&amp;amp;" in page
    assert "<b>really</b>" in page                 # **bold** is the one markup there is
    assert "**" not in visible(page)
    # Every one of the fields above, whole and unescaped once, in the page's text.
    assert visible(page).count(NASTY) == 32
    assert 'href="https://x.example/?a=1&amp;b=&#34;onload=&#34;x"' in page
    assert 'href="mailto:a@b.c"' in page and 'href="https://p.example/?a=1&amp;b=2"' in page


def test_the_word_export_prints_text_as_it_was_typed():
    out = docx.Document(io.BytesIO(rr._build_docx(nasty(), "a4")))
    text = "\n".join(p.text for p in out.paragraphs)
    assert text.count("<b>Tom</b>") >= 20 and "&amp;amp;" not in text


def test_contact_and_tracer_links_still_link(client, test_db):
    from backend.models.db import Setting, TracerLink
    test_db.add_all([Setting(key="tracer_links_enabled", value="true"),
                     Setting(key="tracer_links_base_url", value="https://t.example")])
    resume = Resume(id=uuid.uuid4(), name="Base", is_base=True, template="garamond_alt", page_format="letter", json_data=document())
    test_db.add(resume)
    test_db.commit()
    page = client.get(f"/api/resumes/{resume.id}/preview").text
    tokens = [t.token for t in test_db.query(TracerLink)]
    assert tokens and all(f'href="https://t.example/cv/{t}"' in page for t in tokens)
    assert 'href="mailto:dana@example.com"' in page and "HIDDEN" not in page


# ── real PDFs ────────────────────────────────────────────────────────────────

def long_document():
    doc = copy.deepcopy(GOLDEN["documents"]["full"])
    line = "shipped a careful and rather long piece of work that wraps over the line " * 2
    doc["experience"] = [{"company": f"Company {i}", "title": f"Role {i}", "date": str(2024 - i),
                          "bullets": [f"R{i}B{j}. {line}" for j in range(6)]} for i in range(12)]
    doc["projects"][0]["bullets"] = ["https://example.com/" + "segment" * 40 + "END"]
    doc["custom_sections"] = [{"id": CERTS, "title": "Notes", "items": [
        {"id": "a", "type": "text", "text": "\n".join(f"NOTE{i}." for i in range(60))}]}]
    return doc


@pytest.mark.asyncio
@pytest.mark.parametrize("template", TEMPLATES)
async def test_real_pdfs(template, monkeypatch):
    import pdfplumber
    from backend.tests.test_pdf_render_sandbox import _chromium_or_skip
    pw, browser = await _chromium_or_skip()
    try:
        async def get_browser():
            return browser
        monkeypatch.setattr(rr, "_get_browser", get_browser)

        async def pdf_text(data):
            pdf = await rr._render_pdf(rr._render_html(data, template, "letter"), format="Letter", print_background=True)
            with pdfplumber.open(io.BytesIO(pdf)) as opened:
                pages = [p.extract_text() or "" for p in opened.pages]
            assert rr._pdf_pages(pdf)[0] == len(pages)
            return pages, rr._pdf_pages(pdf)[1], re.sub(r"\s+", "", "".join(pages)).lower()

        pages, fill, text = await pdf_text(document())
        assert len(pages) == 1 and fill is None
        order(text, "coreskills", "kafka", "northwindtraders", "certifications", "cloudpractitioner", "engineerwith9years",
              "tally", "conferencetalk")
        assert not re.search("hidden|suggested|universityofporto", text)

        pages, fill, text = await pdf_text(long_document())
        assert len(pages) > 2 and 0 < fill <= 100
        order(text, *(f"r{i}b{j}." for i in range(12) for j in range(6)), "tally", *(f"note{i}." for i in range(60)))
        # An unbroken link wraps: what runs off the page is not in the PDF at all.
        assert "segment" * 40 + "end" in re.sub("[▸•–]", "", text)

        pages, _, text = await pdf_text(nasty())
        assert text.count(re.sub(r"\s+", "", '& "Jerry\'s" AT&T &amp; 5 < 6').lower()) >= 20
    finally:
        await browser.close()
        await pw.stop()


@pytest.mark.parametrize("pdf,expected", [(b"%PDF-1.4\n/Type /Page\n", 1), (b"junk", 1),
                                          (b"/Type /Pages /Type /Page /Type /Page", 2)])
def test_an_unreadable_pdf_still_gets_a_page_count(pdf, expected):
    assert rr._pdf_pages(pdf) == (expected, None)
