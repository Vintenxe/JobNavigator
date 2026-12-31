"""What a tailor run may send and log: the résumé's text, the job and the user's notes. Contact data,
demographics, work authorization, pay and the scoring profile stay here, on every path: a résumé,
the Persona, a copy tailored again, the second try after a reply without JSON, and a failure whose
message repeats all that was sent."""
import json
import logging
import uuid

import pytest

from backend.analyzer.grounding_rules import TAILOR_GROUNDING
from backend.models.db import Account, Job, JobRun, LlmCallLog, Persona, Resume, Setting

SECRET = "ZQSENTINEL"
HEADER = {"name": f"{SECRET}-name", "title": f"{SECRET}-headline", "email": f"{SECRET}-mail@example.com", "phone": f"+1 555 {SECRET}",
          "location": f"{SECRET}-city", "contact_items": [{"text": f"{SECRET}-mail@example.com", "url": f"mailto:{SECRET}@example.com"},
                                                          {"text": f"{SECRET}-in", "url": f"https://linkedin.example/{SECRET}"}]}
DOCUMENT = {
    "header": HEADER, "summary": "Support specialist with 6 years.", "skills": {"Tools": "Jira, Python"},
    "experience": [{"company": "Contoso", "title": "Support Specialist", "date": "2018 - 2024", "bullets": ["Closed tickets in Jira"],
                    "suggested_bullets": [f"{SECRET}-suggestion"], "_note": f"{SECRET}-entry", "reference": {"phone": f"{SECRET}-boss"}}],
    "education": [{"school": "Some College", "degree": "BA", "year": "2017"}],
    "custom_sections": [{"id": "custom:hidden0001", "title": "Private", "items": [{"id": "a", "type": "text", "text": f"{SECRET}-hidden"}]},
                        {"id": "custom:shown00001", "title": "Volunteering", "items": [{"id": "b", "type": "text", "text": "Ran a food bank"}]}],
    "section_layout": [{"id": "custom:hidden0001", "hidden": True}],
    "_tailor_notes": f"{SECRET}-old-notes", "_tailor_context": {"job_description": f"{SECRET}-old-posting"},
    "_score": {"report": f"{SECRET}-report"}, "_tailor_review": [{"proposed": f"{SECRET}-claim"}],
}
REPLY = json.dumps({"summary": "Support specialist with 6 years in Jira.", "experience": [], "skills": {}})


def _seed(db, base):
    persona = Persona(
        contact={"first_name": SECRET, "email": f"{SECRET}@example.com", "phone": SECRET, "address": SECRET},
        work_auth={"authorized_us": SECRET, "visa_status": SECRET, "requires_sponsorship_now": SECRET},
        demographics={"gender": SECRET, "race": SECRET, "veteran_status": SECRET, "disability": SECRET},
        compensation={"desired_salary": SECRET}, preferences={"values": SECRET},
        scoring_profile={"clearance": {"level": SECRET}, "objectives": SECRET}, qa_bank=[{"q": SECRET, "a": SECRET}],
        resume_content=DOCUMENT)
    job = Job(external_id=uuid.uuid4().hex, title="Support Engineer", company="Acme", description="We need support in Jira.")
    db.add_all([persona, job, Setting(key="tailor_auto_quick_score", value="off"), Setting(key="cv_tailor_llm_provider", value="ollama"),
                Setting(key="cv_tailor_llm_model", value="m"), Setting(key="cv_tailor_prompt", value="{resume_json}\n{job_description}"),
                Setting(key="persona_tailor_prompt", value="Pool: {persona_json}\n{job_description}")])
    if base == "persona":
        db.commit()
        return "persona", str(job.id)
    parent = Resume(name="Base", is_base=True, json_data=DOCUMENT)
    db.add(parent)
    db.flush()
    resume = parent if base == "resume" else Resume(name="Copy", is_base=False, parent_id=parent.id, job_id=job.id, json_data=DOCUMENT)
    db.add(resume)
    db.commit()
    return str(resume.id), str(job.id)


@pytest.fixture
def run(test_db, monkeypatch, caplog):
    """Tailor through the launcher, with `replies` in the provider's place: (what was sent, the run)."""
    import backend.job_monitor as mon
    from backend.analyzer import llm_client
    from backend.api import routes_resumes as rr

    async def go(base, replies, **request):
        base_id, job_id = _seed(test_db, base)
        sent, left = [], iter(replies)

        async def dispatch(provider, model, api_key, prompt, system, max_tokens, **more):
            sent.append(f"{system}\n{prompt}\n{more}")
            reply = next(left)
            if isinstance(reply, Exception):   # a provider that repeats the request in its error
                raise type(reply)(f"{reply}: {system} {prompt}")
            return {"text": reply, "usage": {}}

        monkeypatch.setattr(llm_client, "_dispatch", dispatch)
        mon._running.clear()
        caplog.set_level(logging.DEBUG)
        run_id, _ = rr.launch_tailor(test_db, base_id, None if "job_description" in request else job_id, **request)
        ended = await mon.wait_for_run(run_id)
        test_db.expire_all()
        return sent, ended
    return go


def _nothing_leaked(db, sent, caplog):
    assert sent and all("Closed tickets in Jira" in s and "Ran a food bank" in s for s in sent)     # the résumé itself is there
    runs = [f"{r.error} {r.result_summary} {r.meta}" for r in db.query(JobRun)]
    calls = [str(c.error) for c in db.query(LlmCallLog)]
    assert runs and calls
    # SQLAlchemy's own debug lines show the rows of the test database; they are off in the app.
    logged = [r.getMessage() for r in caplog.records if r.name.startswith("jobnavigator")]
    assert logged
    for where, texts in (("prompt", sent), ("run history", runs), ("call log", calls), ("log", logged)):
        assert not [t for t in texts if SECRET in t], where


@pytest.mark.asyncio
@pytest.mark.parametrize("base", ["resume", "persona", "copy"])
@pytest.mark.parametrize("replies,ok", [([REPLY], True), (["I cannot do that.", REPLY], True), (["No.", "No."], False),
                                        ([ValueError("refused")], False)], ids=["reply", "second try", "no json", "error"])
async def test_no_private_data_leaves(test_db, run, caplog, base, replies, ok):
    sent, ended = await run(base, replies)
    assert len(sent) == len(replies) and (ended.error is None) is ok
    _nothing_leaked(test_db, sent, caplog)
    if ok:
        copy = test_db.query(Resume).order_by(Resume.created_at.desc()).first()
        assert copy.json_data["header"] == HEADER       # the copy still has the user's header
        assert not {"_score", "_tailor_notes", "_tailor_context"} & set(copy.json_data)


@pytest.mark.asyncio
async def test_a_pasted_posting_and_notes_are_all_that_is_added(test_db, run, caplog):
    sent, ended = await run("resume", [REPLY], job_description="Pasted posting about Jira.", notes="I also ran the phones.")
    assert ended.error is None and "Pasted posting" in sent[0] and "I also ran the phones." in sent[0]
    _nothing_leaked(test_db, sent, caplog)


@pytest.mark.asyncio
async def test_another_accounts_persona_is_never_read(test_db, run, caplog):
    """The Persona of the account that asked, also when another account has one."""
    from backend.accounts.context import unscoped
    with unscoped():
        other = Account(name="Other", role="member")
        test_db.add(other)
        test_db.flush()
        test_db.add(Persona(id=99, account_id=other.id, resume_content={"summary": f"{SECRET}-other"}))
        test_db.commit()
    sent, ended = await run("persona", [REPLY])
    assert ended.error is None
    _nothing_leaked(test_db, sent, caplog)


def test_the_rules_themselves_ask_for_none_of_it():
    assert not [w for w in ("email", "phone", "address", "gender", "sponsorship") if w in TAILOR_GROUNDING.lower()]
