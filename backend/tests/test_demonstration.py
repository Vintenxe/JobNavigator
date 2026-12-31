"""The whole path once, on synthetic data, through the API: a search with several terms where one
board refuses, one job per posting with all its finders, scoring against two résumés and the
user's confirmed facts, a score going out of date, and a résumé with moved, hidden and own
sections exported to Word. The model, the boards and the network are stand-ins; the rest is the
code a user runs. Runs on SQLite, and on PostgreSQL when JN_TEST_PG_URL is set."""
import asyncio
import io
import json
import re

import pytest

from backend.accounts.context import use_account
from backend.models import db as m
from backend.scraper import orchestrator as orch
from backend.tests.pg_support import PG_URL, pg_fresh  # noqa: F401
from backend.tests.test_search_groups import boards  # noqa: F401

POSTING = ("Acme runs the campus network of a public agency. You will operate routers, switches and firewalls, "
           "write change plans and keep the documentation current. " * 90 +
           "\n\nRequirements\n- U.S. citizenship is required.\n- Must be able to obtain a Secret clearance.\n"
           "- 5 years of network operations or an equivalent degree.\n- Security+ is preferred.\n")


def _row(site, n, title, req=None, text=POSTING, **kw):
    direct = f"https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/Austin/Network-Engineer_{req}" if req else None
    return {"id": f"{site}-{n}", "site": site, "title": title, "company": "Acme", "job_url": f"https://{site}.test/jobs/{n}",
            "job_url_direct": direct, "description": text, "location": "Austin, TX, USA", "min_amount": 110000,
            "max_amount": 150000, "interval": "yearly", "currency": "USD", "job_type": "fulltime", "date_posted": None, **kw}


@pytest.fixture(params=["sqlite", "postgresql"])
def demo(request, monkeypatch):
    """(HTTP client, owner id) on either database."""
    if request.param == "sqlite":
        client = request.getfixturevalue("api_client")
        from backend.seed import seed_settings
        s = m.SessionLocal()
        owner = m.get_owner_id(s)
        seed_settings(s)
        s.close()
        yield client, owner
        return
    if not PG_URL:
        pytest.skip("JN_TEST_PG_URL is not set")
    request.getfixturevalue("pg_fresh")
    from unittest.mock import MagicMock

    from fastapi.testclient import TestClient

    import backend.main as main
    import backend.scheduler as sched
    for name in ("create_tables", "run_seeds", "cleanup_stale_runs"):
        monkeypatch.setattr(main, name, lambda: None)
    monkeypatch.setattr(sched, "configure_scheduler", lambda: None)
    monkeypatch.setattr(sched, "scheduler", MagicMock())
    monkeypatch.setattr("backend.upgrade_backup.prepare_upgrade", lambda *a, **k: None)
    s = m.SessionLocal()
    with use_account(None):
        owner = s.query(m.Account).filter(m.Account.role == "owner").one().id
    with use_account(owner):      # the seeded sample résumé and companies are not part of this
        s.query(m.Resume).delete()
        s.query(m.Company).delete()
        s.commit()
    s.close()
    with TestClient(main.app) as client:
        yield client, owner


@pytest.fixture
def model(monkeypatch):
    """A stand-in for the model: answers from what the prompt really says, and keeps every prompt."""
    import backend.analyzer.cv_scorer as sc
    calls = []

    async def call(prompt, system="", max_tokens=0, cached_prefix=None, **kw):
        whole = f"{cached_prefix or ''}\n{prompt}"
        calls.append(whole)
        labels = re.findall(r"Resume Version \d+ — (.*?):\n", whole)
        scores = {label: 78 if label == "Systems" else 72 for label in labels}
        best = max(scores, key=scores.get)
        reply = {"scores": scores, "best_cv": best}
        if "requirement_mapping" in whole:
            citizen = "[attested]" in whole and "citizen" in whole.split("[attested]", 1)[1].lower()
            total = scores[best]
            reply |= {
                "breakdown": {"skills": 16, "experience": 16, "domain": 16, "role": 16, "requirements": total - 64},
                "summary": "A good match.", "keyword_coverage_pct": 80, "matched_keywords": [], "missing_keywords": [],
                "hard_blockers": [], "ats_tip": "",
                "requirement_mapping": [
                    {"requirement": "U.S. citizenship", "classification": "required",
                     "status": "met" if citizen else "unverified", "evidence": "confirmed by the user" if citizen else None},
                    {"requirement": "Able to obtain a Secret clearance", "classification": "required", "status": "unverified"},
                    {"requirement": "Security+", "classification": "preferred", "status": "not_met",
                     "evidence": "in progress, not earned"}]}
        return {"text": json.dumps(reply), "usage": {}, "provider": "stand-in", "model": "stand-in-1"}
    monkeypatch.setattr(sc, "call_llm", call)
    return calls


def _in_account(owner, coro_fn):
    async def go():
        with use_account(owner):
            return await coro_fn()
    return asyncio.run(go())


def test_the_whole_path(demo, boards, model):  # noqa: F811
    client, owner = demo

    def ok(r):
        assert r.status_code < 300, r.text
        return r.json()

    # Two résumés and what the user confirms about themselves.
    base = {"header": {"name": "Sam Sample"}, "summary": "Network engineer.",
            "experience": [{"company": "Initech", "title": "Network Engineer", "date": "2018 - 2024", "location": "Austin",
                            "bullets": ["Ran a campus network"]}],
            "skills": {"Network": "OSPF, BGP"}, "education": [], "projects": [], "publications": []}
    for name in ("Networks", "Systems"):
        ok(client.post("/api/resumes", json={"name": name, "json_data": base}))
    ok(client.patch("/api/persona", json={
        "work_auth": {"authorized_us": True, "work_auth_type": "citizen"},
        "demographics": {"gender": "female", "disability_status": "no"},
        "contact": {"phone": "555-0100", "email": "sam@example.com"},
        "scoring_profile": {"min_compensation": 120000, "certifications": [{"name": "Security+", "status": "in_progress"}]}}))

    # An old one-term search, commas and all, and a new search with four terms.
    legacy = ok(client.post("/api/searches", json={"name": "Legacy", "search_term": 'router, "layer 3" OR switch', "sources": ["indeed"]}))
    assert legacy["search_terms"] is None and legacy["title_exclude_keywords"] == []
    group = ok(client.post("/api/searches", json={
        "name": "Networks", "sources": ["indeed", "linkedin"], "auto_scoring_depth": "light",
        "search_terms": ["network engineer", "network administrator", "noc engineer", "NETWORK ENGINEER"]}))
    assert [t["term"] for t in group["search_terms"]] == ["network engineer", "network administrator", "noc engineer"]

    same = _row("indeed", 1, "Network Engineer", "R-1001")
    boards.rows = {
        "network engineer": [same, _row("indeed", 2, "Network Engineer", "R-1002")],     # same text, another opening
        "network administrator": [same],                                                    # the same posting again
        "noc engineer": [_row("indeed", 3, "NOC Engineer", text="Watch the alarms at night. " * 20)],
        'router, "layer 3" OR switch': [same]}
    boards.errors = {"network engineer": {"linkedin": "LinkedIn response status code 429"}}

    result = _in_account(owner, lambda: orch._run_search_by_id(group["id"]))
    totals = result["query_breakdown"]["totals"]
    assert (totals["fetched"], totals["unique"], totals["new"]) == (4, 3, 3), totals
    assert [c["site_name"] for c in boards.calls][1:] == [["indeed"], ["indeed"]], "LinkedIn was asked again after its 429"
    status = {(q["term"], q["source"]): q["status"] for q in result["query_breakdown"]["queries"]}
    assert status[("network engineer", "linkedin")] == "failed" and status[("noc engineer", "linkedin")] in ("cooldown", "skipped")

    jobs = {j["title"] + (j["requisition_id"] or ""): j for j in ok(client.get("/api/jobs"))["jobs"]}
    assert set(jobs) == {"Network EngineerR-1001", "Network EngineerR-1002", "NOC Engineer"}, "a role was lost or doubled"
    first, second = jobs["Network EngineerR-1001"], jobs["Network EngineerR-1002"]
    assert {b["query"] for b in first["matched_by"]} == {"network engineer", "network administrator"}
    assert first["clearance"]["level"] and first["pay"] == {"min": 110000, "max": 150000, "currency": "USD", "period": "year"}
    assert (second["possible_copy_of"] or first["possible_copy_of"]) is not None      # flagged, not hidden

    # Each new job was scored once; a second run finds and scores nothing new.
    assert len(model) == 3
    again = _in_account(owner, lambda: orch._run_search_by_id(group["id"]))
    old = _in_account(owner, lambda: orch._run_search_by_id(legacy["id"]))
    assert again["new_jobs"] == old["new_jobs"] == 0 and len(model) == 3
    assert boards.calls[-1]["search_term"] == 'router, "layer 3" OR switch', "an old term was split"
    assert "LinkedIn" in {c["label"] for c in ok(client.get("/api/searches"))[-1]["cooldowns"]}

    # A Full report: requirements at the end of a long posting and the confirmed facts reach the model.
    from backend.analyzer.cv_scorer import score_single_job
    summary = _in_account(owner, lambda: score_single_job(first["id"], None, "full"))
    assert summary.endswith("full"), summary
    prompt = model[-1]
    assert "able to obtain a Secret clearance" in prompt and "characters left out" in prompt
    for private in ("555-0100", "sam@example.com", "female", "disability"):
        assert private not in "\n".join(model)
    scored = ok(client.get(f"/api/jobs/{first['id']}"))
    assert scored["score_state"] == "scored" and scored["best_cv"] == "Systems"
    report = scored["scoring_report"]["Systems"]
    assert sum(report["breakdown"].values()) == scored["cv_scores"]["Systems"]
    assert [r["status"] for r in report["requirement_mapping"]] == ["met", "unverified", "not_met"]
    assert report["hard_blockers"] == []
    assert scored["score_meta"]["Systems"]["report_current"] and scored["score_meta"]["Networks"]["report_depth"] != "full"

    # Move Skills up, add a section, hide the summary: the document follows and the score is out of date.
    resume = next(r for r in ok(client.get("/api/resumes")) if r["name"] == "Systems")
    data = {**ok(client.get(f"/api/resumes/{resume['id']}"))["json_data"],
            "section_layout": [{"id": "skills"}, {"id": "custom:certs001"}, {"id": "summary", "hidden": True}, {"id": "experience"}],
            "custom_sections": [{"id": "custom:certs001", "title": "Certifications",
                                 "items": [{"id": "i1", "type": "bullets", "bullets": ["CCNA, 2023"]}]}]}
    data["summary"] = "HIDDEN SUMMARY"
    data["experience"][0]["suggested_bullets"] = ["UNVERIFIED SUGGESTION"]
    ok(client.patch(f"/api/resumes/{resume['id']}", json={"json_data": data}))
    calls = len(model)
    stale = ok(client.get(f"/api/jobs/{first['id']}"))
    assert stale["score_state"] == "stale" and stale["score_meta"]["Systems"]["stale"] == ["resume_changed"]
    assert stale["cv_scores"] == scored["cv_scores"] and len(model) == calls, "rescored without being asked"

    from docx import Document
    word = client.get(f"/api/resumes/{resume['id']}/docx")
    text = "\n".join(p.text for p in Document(io.BytesIO(word.content)).paragraphs)
    assert text.index("OSPF") < text.index("CCNA, 2023") < text.index("Ran a campus network")
    assert "HIDDEN" not in text and "UNVERIFIED" not in text
    html = client.get(f"/api/resumes/{resume['id']}/preview").text
    assert html.index("OSPF") < html.index("CCNA, 2023") < html.index("Ran a campus network") and "HIDDEN" not in html

    # The other résumé, saved the old way, is as it was.
    untouched = next(r for r in ok(client.get("/api/resumes")) if r["name"] == "Networks")
    old_data = ok(client.get(f"/api/resumes/{untouched['id']}"))["json_data"]
    assert "section_layout" not in old_data and old_data["experience"] == base["experience"]
