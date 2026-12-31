"""A tailor rewrites wording. Employers, titles, dates, numbers and skills stay the user's own:
what the reply adds goes to a review list, and the résumé it started from is never changed."""
import copy
import json
import uuid

import pytest

from backend.analyzer.tailor_merge import merge_tailored, prompt_sections, without_run_state
from backend.api import routes_resumes as rr
from backend.models.db import Job, Persona, Resume, ResumeVersion, Setting

BASE = {
    "header": {"name": "Dana Okonkwo", "contact_items": [{"text": "dana@example.com", "url": "mailto:dana@example.com"}]},
    "summary": "Engineer with 9 years on payment systems.",
    "experience": [
        {"company": "Northwind Traders", "title": "Senior Engineer", "location": "Lisbon", "date": "2021 - Present",
         "description": "Payments platform, 14 services.",
         "bullets": ["Cut p95 latency by **38%** across 14 services", "Led the move of 5 engineers to Go"],
         "suggested_bullets": ["OLD SUGGESTION"]},
        {"company": "Contoso", "title": "Engineer", "location": "Porto", "date": "2016 - 2021",
         "bullets": ["Built the ledger export for 1,200 merchants", "Ran the KYC onboarding flows"]},
    ],
    "skills": {"Languages": "Go, Python, SQL", "Tools": "Kafka, PostgreSQL"},
    "education": [{"school": "University of Porto", "degree": "BSc Computer Science", "year": "2016"}],
    "projects": [], "publications": [],
    "future_key": {"kept": True},
}
NORTHWIND = {"company": "Northwind Traders", "title": "Senior Engineer", "date": "2021 - Present"}
CONTOSO = {"company": "Contoso", "title": "Engineer", "date": "2016 - 2021"}


def merge(reply, base=BASE, notes=None):
    before = copy.deepcopy(base)
    data, review = merge_tailored(base, reply, notes)
    assert base == before
    assert (data.get("_tailor_review") or []) == review
    return data, review


# ── roles ────────────────────────────────────────────────────────────────────

def test_a_reordered_reply_lands_on_the_right_employers():
    data, review = merge({"experience": [
        {**CONTOSO, "bullets": ["Built the ledger export used by 1,200 merchants", "Ran KYC onboarding"]},
        {**NORTHWIND, "bullets": ["Reduced p95 latency by **38%** across 14 services", "Moved 5 engineers to Go"]}]})
    assert [e["company"] for e in data["experience"]] == ["Northwind Traders", "Contoso"]
    assert data["experience"][0]["bullets"][0].startswith("Reduced p95")
    assert data["experience"][1]["bullets"] == ["Built the ledger export used by 1,200 merchants", "Ran KYC onboarding"]
    assert review == []


def test_a_dropped_role_stays_and_an_invented_one_does_not_come_in():
    data, review = merge({"experience": [{"company": "Fabrikam", "title": "CTO", "bullets": ["Ran it all"]},
                                         {**CONTOSO, "bullets": ["Exported ledgers for 1,200 merchants", "KYC flows"]}]})
    assert [e["company"] for e in data["experience"]] == ["Northwind Traders", "Contoso"]
    assert data["experience"][0]["bullets"] == BASE["experience"][0]["bullets"]
    assert [(r["kind"], r["proposed"], r["kept"]) for r in review] == [("role", "Fabrikam · CTO", None)]


def test_the_facts_of_a_role_are_the_users():
    data, _ = merge({"header": {"name": "Someone"}, "education": [{"school": "MIT"}], "certifications": ["AWS"],
                     "experience": [{"company": "Northwind Traders", "title": "Principal Engineer", "date": "2015 - Present",
                                     "location": "London", "team": "x", "bullets": ["Cut latency by 38%", "Moved 5 engineers"]}]})
    role = data["experience"][0]
    assert {k: role[k] for k in ("company", "title", "date", "location")} == {
        k: BASE["experience"][0][k] for k in ("company", "title", "date", "location")}
    assert "team" not in role and "certifications" not in data
    for key in ("header", "education", "projects", "publications", "future_key"):
        assert data[key] == BASE[key]


def test_two_stints_at_one_employer_are_told_apart():
    base = {"experience": [{"company": "Acme", "title": "PM", "date": "2020 - 2022", "bullets": ["Launched the billing portal"]},
                           {"company": "Acme Inc.", "title": "PM", "date": "2014 - 2016", "bullets": ["Wrote the warehouse handbook"]}]}
    data, _ = merge({"experience": [{"company": "Acme", "title": "PM", "bullets": ["Authored the warehouse handbook"]},
                                    {"company": "Acme", "title": "PM", "bullets": ["Shipped the billing portal"]}]}, base)
    assert [e["bullets"][0] for e in data["experience"]] == ["Shipped the billing portal", "Authored the warehouse handbook"]


def test_an_entry_without_a_name_goes_by_position():
    data, _ = merge({"experience": [{"bullets": ["Lowered p95 latency by 38%", "Moved the team to Go"]}, "junk", None]})
    assert data["experience"][0]["bullets"] == ["Lowered p95 latency by 38%", "Moved the team to Go"]


# ── numbers ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bullet,supported", [
    ("Cut p95 latency by 38 percent across 14 services", True),
    ("Cut p95 latency by 45% across 14 services", False),
    ("Cut p95 latency for 38 services", False),               # 38% is not 38 services
    ("Cut p95 latency for fourteen services", True),
    ("Cut p95 latency for twenty services", False),
    ("Doubled throughput while cutting p95 latency", False),
    ("Cut p95 latency, saving $2.5M", False),
    ("Cut p95 latency for 1.2K merchants", False),            # Contoso's number, not this role's
])
def test_a_number_the_role_does_not_show_reverts_the_bullet(bullet, supported):
    data, review = merge({"experience": [{**NORTHWIND, "bullets": [bullet, "Led the move of 5 engineers to Go"]}]})
    kept = BASE["experience"][0]["bullets"][0]
    assert data["experience"][0]["bullets"] == [bullet if supported else kept, "Led the move of 5 engineers to Go"]
    assert len(review) == (0 if supported else 1)
    if review:
        assert review[0]["kind"] == "bullet" and review[0]["proposed"] == bullet and review[0]["kept"] == kept
        assert review[0]["where"] == "Experience · Northwind Traders · Senior Engineer"
        assert "is not in the résumé or your notes" in review[0]["reason"]


def test_digits_in_a_name_are_not_a_quantity():
    base = {"experience": [{**NORTHWIND, "bullets": ["Cut p95 latency for B2B clients, with files on S3"]}]}
    text = "Cut p95 latency on S3 and B2B traffic"
    data, review = merge({"experience": [{**NORTHWIND, "bullets": [text]}]}, base)
    assert data["experience"][0]["bullets"] == [text] and review == []


def test_the_same_quantity_may_be_written_another_way():
    data, review = merge({"experience": [{**CONTOSO, "bullets": ["Ledger export for 1.2K merchants", "Ran KYC onboarding"]}]})
    assert data["experience"][1]["bullets"][0] == "Ledger export for 1.2K merchants" and review == []


def test_a_number_from_the_notes_counts():
    reply = {"experience": [{**NORTHWIND, "bullets": ["Cut p95 latency by 38% for 90 tenants", "Moved 5 engineers"]}]}
    assert merge(reply)[1]
    data, review = merge(reply, notes="The platform had 90 tenants.")
    assert review == [] and "90 tenants" in data["experience"][0]["bullets"][0]


def test_more_bullets_than_the_role_has_are_not_taken():
    data, review = merge({"experience": [{**CONTOSO, "bullets": ["Built the ledger export", "Ran KYC onboarding",
                                                                 "Mentored juniors on Kubernetes"]}]})
    assert data["experience"][1]["bullets"] == ["Built the ledger export", "Ran KYC onboarding"]
    assert [(r["kind"], r["proposed"], r["kept"]) for r in review] == [("bullet", "Mentored juniors on Kubernetes", None)]


@pytest.mark.parametrize("summary,supported", [
    ("Payments engineer with 9 years of experience.", True),
    ("Payments engineer with 8+ years of experience.", True),          # the role dates show it
    ("Payments engineer with 25 years of experience.", False),
    ("Payments engineer who saved $4M.", False),
])
def test_the_summary_claims_no_new_number(summary, supported):
    data, review = merge({"summary": summary})
    assert data["summary"] == (summary if supported else BASE["summary"])
    assert [r["kind"] for r in review] == ([] if supported else ["summary"])


def test_a_description_is_rewritten_but_not_made_up():
    data, review = merge({"experience": [{**NORTHWIND, "description": "Platform for payments, 14 services"},
                                         {**CONTOSO, "description": "A 300-person bank"}]})
    assert data["experience"][0]["description"] == "Platform for payments, 14 services"
    assert "description" not in data["experience"][1] and review == []
    data, review = merge({"experience": [{**NORTHWIND, "description": "Payments platform, 40 services"}]})
    assert data["experience"][0]["description"] == BASE["experience"][0]["description"]
    assert [r["kind"] for r in review] == ["description"]


# ── skills ───────────────────────────────────────────────────────────────────

def test_a_skill_nothing_shows_goes_to_the_review():
    data, review = merge({"skills": {"Languages": "Python, Go, Rust", "Tools": "PostgreSQL, Kafka, KYC flows",
                                     "Cloud": "Kubernetes, Terraform"}})
    assert data["skills"] == {"Languages": "Python, Go", "Tools": "PostgreSQL, Kafka, KYC flows"}
    assert [(r["where"], r["proposed"]) for r in review] == [
        ("Skills · Languages", "Rust"), ("Skills · Cloud", "Kubernetes"), ("Skills · Cloud", "Terraform")]


def test_the_words_of_a_skill_must_stand_together_in_the_resume():
    base = {"skills": {"Core": "Go"}, "experience": [{"company": "A", "title": "T", "bullets": ["Ran the machine shop", "Built learning paths"]}]}
    _, review = merge({"skills": {"Core": "Go, Machine Learning"}}, base)
    assert [r["proposed"] for r in review] == ["Machine Learning"]


def test_a_skill_from_the_notes_counts_and_list_rows_stay_lists():
    base = {**BASE, "skills": {"Languages": ["Go", "Python"]}}
    data, review = merge({"skills": {"languages": ["Python", "Go", "Terraform", 7]}}, base, notes="I use Terraform daily")
    assert data["skills"] == {"Languages": ["Python", "Go", "Terraform"]} and review == []


@pytest.mark.parametrize("value", [{}, [], None, "Go", 5, {"Cloud": "Kubernetes"}, {"Languages": {"x": 1}}])
def test_unusable_skills_leave_the_users_own(value):
    assert merge({"skills": value})[0]["skills"] == BASE["skills"]


# ── shapes, suggestions, leftovers ───────────────────────────────────────────

@pytest.mark.parametrize("reply", [None, [], "text", {}, {"summary": None, "experience": None},
                                   {"summary": ["x"], "experience": {"0": {}}}, {"summary": " ", "experience": [[], 3]},
                                   {"experience": [{**NORTHWIND, "bullets": []}, {**CONTOSO, "bullets": "one string"}]},
                                   {"experience": [{**NORTHWIND, "bullets": [None, 4, {"x": 1}]}]}])
def test_a_reply_of_the_wrong_shape_changes_nothing(reply):
    data, review = merge(reply)
    assert data == without_run_state(BASE) and review == []


def test_suggestions_are_questions_or_marked_as_unverified():
    data, _ = merge({"experience": [{**NORTHWIND, "suggested_bullets": [
        "Did you run Kubernetes here?", "Reduced cloud cost by 40%", {"text": "Who were the vendors?"}, "", 9]}]})
    assert data["experience"][0]["suggested_bullets"] == [
        "Did you run Kubernetes here?", "Unverified: Reduced cloud cost by 40%", "Who were the vendors?"]
    assert "suggested_bullets" not in data["experience"][1]


def test_nothing_of_an_earlier_run_is_inherited():
    source = {**BASE, "_score": {"Tailored": 91}, "_tailor_notes": "old", "_tailor_context": {"job_description": "old"},
              "_tailor_review": [{"kind": "skill"}], "footer_enabled": True}
    data, _ = merge({"summary": "Payments engineer."}, source)
    assert not [k for k in data if k.startswith("_")]
    assert data["footer_enabled"] is True and data["future_key"] == {"kept": True}
    assert "OLD SUGGESTION" not in json.dumps(data)


HIDDEN = {**BASE, "section_layout": [{"id": "skills", "hidden": True}, {"id": "summary", "hidden": True}, {"id": "custom:certs0001"},
                                     {"id": "custom:secret001", "hidden": True}],
          "custom_sections": [{"id": "custom:certs0001", "title": "Certifications", "items": [{"id": "a", "type": "text", "text": "Scrum Master 2022"}]},
                              {"id": "custom:secret001", "title": "Private", "items": [{"id": "a", "type": "text", "text": "SECRET"}]}]}


def test_hidden_sections_are_neither_sent_nor_rewritten():
    sections, extra = prompt_sections(HIDDEN)
    sent = json.dumps(sections) + extra
    assert "Kafka" not in sent and "9 years" not in sent and "SECRET" not in sent and "OLD SUGGESTION" not in sent
    assert extra == "## Certifications\nScrum Master 2022"
    data, review = merge({"summary": "New", "skills": {"Tools": "Kafka"},
                          "experience": [{**NORTHWIND, "bullets": ["Cut p95 latency by 38%", "Used Kafka"]}]}, HIDDEN)
    assert data["summary"] == BASE["summary"] and data["skills"] == BASE["skills"]
    assert data["section_layout"] == HIDDEN["section_layout"] and data["custom_sections"] == HIDDEN["custom_sections"]
    # Kafka stands in the hidden section only, so nothing the reader sees shows it.
    assert [(r["proposed"], r["kept"], r["reason"]) for r in review] == [
        ("Used Kafka", BASE["experience"][0]["bullets"][1], "Kafka is not in the résumé or your notes")]


def test_a_list_of_skills_reaches_the_prompt():
    assert prompt_sections({"skills": [{"category": "Tools", "items": ["Jira"]}]})[0]["skills"] == {"Tools": "Jira"}


# ── the run ──────────────────────────────────────────────────────────────────

def _setup(db, base_data=BASE):
    base = Resume(id=uuid.uuid4(), name="SRE", is_base=True, template="inter", json_data=copy.deepcopy(base_data))
    job = Job(id=uuid.uuid4(), title="Staff", company="Fabrikam", external_id=f"m-{uuid.uuid4()}", description="Kubernetes, 10x growth")
    db.add_all([base, job, Setting(key="cv_tailor_prompt", value="{resume_json}\n{job_description}"),
                Setting(key="tailor_auto_quick_score", value="off")])
    db.commit()
    return base, job


def _reply(monkeypatch, reply):
    seen = {}

    async def fake(prompt, system, max_tokens=3000):
        seen["prompt"], seen["system"] = prompt, system
        return {"text": json.dumps(reply), "usage": {}}
    monkeypatch.setattr("backend.analyzer.llm_client.call_cv_tailor_llm", fake)
    return seen


@pytest.mark.asyncio
async def test_a_run_makes_a_guarded_copy_and_leaves_the_base_alone(test_db, monkeypatch, caplog):
    base, job = _setup(test_db, HIDDEN)
    stored, updated = copy.deepcopy(base.json_data), base.updated_at
    seen = _reply(monkeypatch, {"experience": [
        {**CONTOSO, "bullets": ["Built the ledger export for 9,999 merchants", "Ran KYC onboarding"]},
        {**NORTHWIND, "bullets": ["Cut p95 latency by 38%", "Moved 5 engineers"], "suggested_bullets": ["Any Kubernetes work?"]}]})
    await rr._tailor_impl(str(base.id), str(job.id), None)

    test_db.expire_all()
    assert test_db.get(Resume, base.id).json_data == stored and test_db.get(Resume, base.id).updated_at == updated
    made = test_db.query(Resume).filter(Resume.is_base.is_(False)).one()
    assert made.parent_id == base.id
    assert made.json_data["experience"][1]["bullets"][0] == BASE["experience"][1]["bullets"][0]
    assert made.json_data["_tailor_review"][0]["reason"].startswith("9,999 is not")
    assert made.json_data["section_layout"] == HIDDEN["section_layout"]
    # The text it started from is its first version.
    version = test_db.query(ResumeVersion).one()
    assert (version.resume_id, version.reason) == (made.id, "tailor")
    assert version.json_data["experience"][0]["bullets"] == BASE["experience"][0]["bullets"]

    assert "Scrum Master 2022" in seen["prompt"] and "do not rewrite or return them" in seen["prompt"]
    assert "SECRET" not in seen["prompt"] and '"Tools"' not in seen["prompt"]
    assert "one short question to the candidate" in seen["system"]
    # Nothing unconfirmed prints, in any template.
    for template in rr.template_paths(rr.TEMPLATES_DIR):
        page = rr._render_html(made.json_data, template, "letter")
        assert "9,999" not in page and "Any Kubernetes work?" not in page and "SECRET" not in page
    assert "9,999" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("summary,used", [
    ("Billing Analyst with 9 years on payment systems.", True),               # the title of the job it is for
    ("Billing Analyst with 9 years on payment systems and Zuora.", False), ("PMP-certified Billing Analyst.", False)])
async def test_a_summary_may_name_the_job_but_not_what_the_job_asks_for(test_db, monkeypatch, summary, used):
    base, job = _setup(test_db)
    job.title, job.description = "Billing Analyst", "You are PMP-certified and work with Zuora."
    test_db.commit()
    _reply(monkeypatch, {"summary": summary})
    await rr._tailor_impl(str(base.id), str(job.id), None)
    test_db.expire_all()
    data = test_db.query(Resume).filter(Resume.is_base.is_(False)).one().json_data
    assert data["summary"] == (summary if used else BASE["summary"])
    assert [(r["kind"], r["proposed"]) for r in data.get("_tailor_review", [])] == ([] if used else [("summary", summary)])


@pytest.mark.asyncio
async def test_the_persona_is_not_changed_by_a_tailor(test_db, monkeypatch):
    _, job = _setup(test_db)
    test_db.add(Persona(id=1, resume_content=copy.deepcopy(BASE)))
    test_db.commit()
    _reply(monkeypatch, {"summary": "Payments engineer.", "experience": [{**NORTHWIND, "bullets": ["Cut p95 latency by 38%"]}]})
    await rr._tailor_impl("persona", str(job.id), None)
    test_db.expire_all()
    assert test_db.query(Persona).one().resume_content == BASE
    made = test_db.query(Resume).filter(Resume.is_base.is_(False)).one()
    assert made.json_data["experience"][0]["bullets"] == ["Cut p95 latency by 38%"]   # a selection from the pool


@pytest.mark.asyncio
async def test_an_unreadable_reply_is_not_logged(test_db, monkeypatch, caplog):
    base, job = _setup(test_db)

    async def fake(prompt, system, max_tokens=3000):
        return {"text": "I would rather not: Dana's résumé says 38%", "usage": {}}
    monkeypatch.setattr("backend.analyzer.llm_client.call_cv_tailor_llm", fake)
    with pytest.raises(Exception):
        await rr._tailor_impl(str(base.id), str(job.id), None)
    assert "parse failed" in caplog.text and "rather not" not in caplog.text


# ── the prompts ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("key", ["cv_tailor_prompt", "persona_tailor_prompt"])
def test_the_default_prompts_ask_and_never_invite_invention(key):
    from backend.seed import DEFAULT_SETTINGS
    prompt = DEFAULT_SETTINGS[key][0]
    assert not rr._INVITES_INVENTION_RE.search(prompt)
    assert "MAY invent" not in prompt and "plausible" not in prompt.lower()
    assert "QUESTIONS to the candidate - never resume text" in prompt
    assert prompt.isascii() and "{resume_json}" in prompt and "{job_description}" in prompt


def test_the_suggestion_rule_covers_a_customised_prompt():
    from backend.analyzer.grounding_rules import TAILOR_GROUNDING, TAILOR_SUGGESTIONS, tailor_grounding
    assert TAILOR_GROUNDING in tailor_grounding(False) and TAILOR_SUGGESTIONS in tailor_grounding(False)
    assert "override any other instruction" in TAILOR_SUGGESTIONS and "Never write a claim" in tailor_grounding(True)


def test_prompt_status(client, test_db):
    from backend.seed import DEFAULT_SETTINGS
    url = "/api/resumes/tailor-prompt-status"
    for key in ("cv_tailor_prompt", "persona_tailor_prompt"):
        test_db.add(Setting(key=key, value=DEFAULT_SETTINGS[key][0]))
    test_db.commit()
    clean = client.get(url).json()
    assert [(p["customised"], p["invites_invention"]) for p in clean["prompts"]] == [(False, False)] * 2
    old = "Tailor {resume_json}. These MAY invent realistic, believable facts/metrics. My own line."
    test_db.query(Setting).filter(Setting.key == "persona_tailor_prompt").one().value = old
    test_db.query(Setting).filter(Setting.key == "cv_tailor_prompt").one().value = "Do not invent anything. {resume_json}"
    test_db.commit()
    reply = client.get(url)
    got = reply.json()
    assert {k: got[k] for k in ("key", "customised", "invites_invention")} == {
        "key": "persona_tailor_prompt", "customised": True, "invites_invention": True}
    assert got["prompts"][0] == {"key": "cv_tailor_prompt", "customised": True, "invites_invention": False}
    assert "My own line" not in reply.text
    # Asking changes nothing: a stored prompt is the user's.
    assert test_db.query(Setting).filter(Setting.key == "persona_tailor_prompt").one().value == old


from backend.tests.r4_support import client  # noqa: E402,F401
