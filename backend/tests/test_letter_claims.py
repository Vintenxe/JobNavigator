"""The check of a generated cover letter: what it says about the user that nothing shows is listed for
the user, the letter itself is never changed, and a letter that says only what is known lists nothing."""
import time
import uuid
from contextlib import asynccontextmanager
from unittest.mock import MagicMock

import pytest

from backend.analyzer.letter_claims import letter_claims, without_claims
from backend.models.db import Account, CoverLetter, Job, Persona, Resume, Setting
from backend.tests.r4_support import _no_outbound, client  # noqa: F401 (fixtures)
from backend.tests.letter_claims_cases import _JOBS, HONEST, HONEST_LINES, INVENTED, INVENTED_LINES, LISTED_ALL_THE_SAME


def _claims(paragraphs, document, title, company, posting, **more):
    return letter_claims(paragraphs, document, posting=posting, job_title=title, company=company, **more)


@pytest.mark.parametrize("name", HONEST)
def test_an_honest_letter_lists_nothing(name):
    *job, paragraphs = HONEST[name]
    assert _claims(paragraphs, *job) == []


@pytest.mark.parametrize("name", INVENTED)
def test_what_a_letter_adds_is_listed_where_it_stands(name):
    *job, paragraphs, expected = INVENTED[name]
    found = _claims(paragraphs, *job)
    for paragraph, said in expected:
        assert [c for c in found if c["where"] == f"Paragraph {paragraph}" and said.lower() in c["text"].lower()], (said, found)
    for claim in found:
        assert set(claim) == {"text", "where", "reason"} and claim["reason"]
        # the editor drops a claim whose text is gone, so it has to be in the letter as it stands
        assert claim["text"] in paragraphs[int(claim["where"].split()[1]) - 1]
        assert claim["reason"][-1] not in " ."


@pytest.mark.parametrize("name,line", [(n, line) for n, lines in HONEST_LINES.items() for line in lines])
def test_an_honest_sentence_lists_nothing(name, line):
    assert _claims([line], *_JOBS[name]) == [] or line in LISTED_ALL_THE_SAME


@pytest.mark.parametrize("name,line", [(n, line) for n, lines in INVENTED_LINES.items() for line in lines])
def test_an_invented_sentence_is_listed(name, line):
    assert _claims([line], *_JOBS[name])


def test_the_users_own_notes_and_preferences_show_it():
    document, title, company, posting = _JOBS["backend"]
    line = "I ran Kafka for two years at Paylane, and climate work with Greenpeace taught me patience."
    assert {c["text"] for c in _claims([line], document, title, company, posting)} == {"Kafka", "Greenpeace"}
    notes = "I ran Kafka at Paylane."
    assert _claims([line], document, title, company, posting, notes=notes, preferences={"referral_source": ["Pat at Greenpeace"]}) == []
    assert _claims([line], document, title, company, posting, notes="I never used Kafka.", preferences={"a": "Greenpeace"})
    # a preference is a wish: it shows no tool and no rank
    assert _claims([line], document, title, company, posting, preferences={"a": "Greenpeace", "b": "a job with Kafka"})
    line = "My notice period is 6 weeks, and I am a senior engineer."
    assert [c["text"] for c in _claims([line], document, title, company, posting, preferences={"notice_period": "6 weeks", "a": "senior roles"})] == ["senior"]


def test_a_hidden_section_shows_nothing():
    document, title, company, posting = _JOBS["backend"]
    hidden = {**document, "custom_sections": [{"id": "custom:aaaa1111", "title": "Other", "items": [{"id": "a", "type": "text", "text": "Kafka"}]}]}
    line = ["I run Kafka in production."]
    assert _claims(line, hidden, title, company, posting) == []
    assert _claims(line, {**hidden, "section_layout": [{"id": "custom:aaaa1111", "hidden": True}]}, title, company, posting)


def test_a_claim_is_quoted_as_the_letter_has_it():
    job = _JOBS["backend"]
    text = "I am an expert in **MS Project** and I’ve led ‘Project Nimbus’ for Oracle."
    for claim in _claims([text], *job):
        assert claim["text"].replace("'", "’") in text.replace("**", "") or claim["text"] == text


@pytest.mark.parametrize("paragraphs", [None, "text", [], [None, 5, ""], [{"a": 1}]])
def test_odd_letters_and_documents(paragraphs):
    for document in (None, {}, {"experience": [None, "x", {"bullets": None}], "header": "x", "skills": None}):
        assert isinstance(letter_claims(paragraphs, document), list)


def test_a_long_letter_is_read_quickly():
    job = _JOBS["backend"]
    started = time.perf_counter()
    for text in ("I built Kafka and Zuora for 7000 users, " * 500, "x" * 20_000, "The Big " * 2500, "(" * 9000 + "I led 5 " * 1000):
        assert len(_claims([text], *job)) <= 30
    assert time.perf_counter() - started < 15


# ── on the letter ────────────────────────────────────────────────────────────

BODY = ["I built Kafka pipelines at Paylane.", "I look forward to hearing from you."]


def _seed(db, notes=None):
    document, title, company, posting = _JOBS["backend"]
    db.add(Setting(key="cover_letter_prompt", value="Voice {voice_instruction} Len {length_instruction} JD {job_description}"))
    resume = Resume(name="Base", is_base=True, template="inter", json_data={**document, **({"_tailor_notes": notes} if notes else {})})
    job = Job(external_id=uuid.uuid4().hex, company=company, title=title, description=posting)
    db.add_all([resume, job])
    db.commit()
    return str(resume.id), str(job.id)


async def _generate(resume_id, job_id, body=BODY, letter_id=None):
    import backend.api.routes_cover_letters as rcl

    async def written(*a):
        return {"greeting": "Dear Dr. Unknown,", "body_paragraphs": list(body), "closing": "Sincerely,", "signature": "Ana"}

    @asynccontextmanager
    async def track(*a, **kw):
        yield MagicMock()
    return await rcl._generate_inner(resume_id, job_id, None, "standard", None, None, lambda db, voice: (None, ""), written, track,
                                     cover_letter_id=letter_id)


@pytest.mark.asyncio
async def test_generate_lists_the_claims_and_regenerate_replaces_them(test_db):
    resume_id, job_id = _seed(test_db)
    summary = await _generate(resume_id, job_id)
    assert summary.endswith("1 claim to check")
    letter = test_db.query(CoverLetter).one()
    assert letter.json_data["_claims"] == [{"text": "Kafka", "where": "Paragraph 1", "reason": "Kafka is not in the résumé or your notes"}]
    assert letter.json_data["body_paragraphs"] == BODY and letter.json_data["greeting"] == "Dear Dr. Unknown,"

    await _generate(resume_id, job_id, ["I built things in Cassandra.", "And in Scala."], str(letter.id))
    test_db.expire_all()
    assert [c["text"] for c in test_db.query(CoverLetter).one().json_data["_claims"]] == ["Cassandra", "Scala"]
    summary = await _generate(resume_id, job_id, ["I built REST APIs in Python."], str(letter.id))
    test_db.expire_all()
    assert "_claims" not in test_db.query(CoverLetter).one().json_data and "check" not in summary


@pytest.mark.asyncio
async def test_the_notes_of_a_tailored_copy_count(test_db):
    await _generate(*_seed(test_db, notes="At Paylane I also built Kafka pipelines."))
    assert "_claims" not in test_db.query(CoverLetter).one().json_data


@pytest.mark.asyncio
async def test_a_letter_from_the_persona_is_checked_against_this_accounts_persona(test_db):
    from backend.accounts.context import unscoped
    _, job_id = _seed(test_db)
    document = _JOBS["backend"][0]
    test_db.add(Persona(resume_content=document, preferences={"values": "calm teams"}, qa_bank=[{"q": "Kafka?", "a": "Kafka"}]))
    with unscoped():
        other = Account(name="Other", role="member")
        test_db.add(other)
        test_db.flush()
        test_db.add(Persona(account_id=other.id, resume_content={"summary": "I built Kafka pipelines"}, preferences={"values": "Kafka"}))
        test_db.commit()
    await _generate("persona", job_id)
    assert [c["text"] for c in test_db.query(CoverLetter).one().json_data["_claims"]] == ["Kafka"]


@pytest.mark.asyncio
async def test_a_failed_check_keeps_the_letter(test_db, monkeypatch, caplog):
    def broken(*a, **kw):
        raise ValueError("Kafka pipelines at Paylane")
    monkeypatch.setattr("backend.api.routes_cover_letters.letter_claims", broken)
    await _generate(*_seed(test_db))
    letter = test_db.query(CoverLetter).one()
    assert letter.json_data["body_paragraphs"] == BODY and "_claims" not in letter.json_data
    assert "was not checked: ValueError" in caplog.text and "pipelines" not in caplog.text


def test_the_list_is_never_printed_and_not_part_of_what_was_sent(api_client, test_db):
    from backend import submitted
    from backend.api.routes_cover_letters import TEMPLATES_DIR, _render_html
    from backend.models.db import Application
    test_db.add(Setting(key="dashboard_api_key", value=""))
    _, job_id = _seed(test_db)
    plain = {"greeting": "Dear team,", "body_paragraphs": BODY}
    listed = {**plain, "_claims": [{"text": "Kafka", "where": "Paragraph 1", "reason": "ZQ-REASON"}]}
    for template in [d.name for d in TEMPLATES_DIR.iterdir() if (d / "template.html.j2").exists()]:
        assert _render_html(listed, template, "letter") == _render_html(plain, template, "letter")
    made = api_client.post("/api/cover-letters", json={"name": "L", "job_id": job_id, "json_data": listed}).json()
    assert api_client.get(f"/api/cover-letters/{made['id']}").json()["json_data"] == listed      # the editor reads it
    assert "ZQ-REASON" not in api_client.get("/api/cover-letters").text
    # removing one in the editor is an ordinary save of the letter
    assert api_client.patch(f"/api/cover-letters/{made['id']}", json={"json_data": {**listed, "_claims": []}}).json()["json_data"]["_claims"] == []
    test_db.expire_all()
    letter = test_db.query(CoverLetter).one()
    letter.json_data = listed
    app = Application(job_id=letter.job_id)
    test_db.add(app)
    test_db.flush()
    submitted.record(test_db, app)
    assert app.submitted_letter["json_data"] == plain and letter.json_data == listed
    assert without_claims(None) == {}


def test_a_batch_tells_how_many_claims_to_check(client, test_db, monkeypatch):
    import backend.job_monitor as mon
    from backend.tests.r4_support import make_job
    from backend.tests.test_generate_batch import _base, _Fakes, _start, _wait
    fakes, base, jobs = _Fakes(monkeypatch), _base(test_db), [make_job(test_db) for _ in range(2)]

    def launch_letter(db, body):
        async def letter():
            mon.note_run_created(cover_letter_id="cl", claims_to_check=3 if body["job_id"] == str(jobs[0].id) else 0)
        return mon.launch_background("generate_cover_letter", letter, scope_key=f"cl:{body['job_id']}")
    monkeypatch.setattr("backend.api.routes_cover_letters.launch_cover_letter", launch_letter)
    out = _wait(client, _start(client, jobs, base).json()["batch_id"])
    assert fakes.tailored and out["jobs"][str(jobs[0].id)]["claims_to_check"] == 3
    assert "claims_to_check" not in out["jobs"][str(jobs[1].id)]


@pytest.mark.parametrize("name,line", [(n, line) for n, lines in INVENTED_LINES.items() for line in lines])
def test_a_title_that_ends_in_the_level_i_hides_no_claim(name, line):
    """"Software Engineer I": the level mark is not the "I" who writes the letter."""
    document, title, company, posting = _JOBS[name]
    assert _claims([line], document, f"{title} I", company, posting)


@pytest.mark.parametrize("line,said", [
    ("As a Software Engineer I have used Kafka in production for five years.", "Kafka"),
    ("As a Software Engineer I have worked for Fabrikam.", "Fabrikam"),
    ("As a Software Engineer I led Kafka migrations.", "Kafka")])
def test_the_writer_after_the_title_is_not_a_level(line, said):
    document, _title, company, posting = _JOBS["backend"]
    assert said in {c["text"] for c in _claims([line], document, "Software Engineer I", company, posting)}


def test_a_long_claim_ends_with_a_whole_word():
    line = ("I negotiated contracts, redesigned forecasting, " + "choreographed weddings, " * 11 + "refurbished bicycles and translated novels.")
    assert len(line) > 300
    for claim in _claims([line], *_JOBS["backend"]):
        assert len(claim["text"]) <= 300
        after = line[line.index(claim["text"]) + len(claim["text"]):]
        assert not after[:1].isalnum()
