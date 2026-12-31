"""GET /api/jobs: the facts, provenance and score state of a row, and the filters over them."""
import sys
import types
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from backend.accounts.context import use_account
from backend.models.db import Account, Job, JobSighting, Search, Setting
from backend.scraper._shared.sightings import Seen, note_sightings
from backend.tests.pg_support import needs_pg, pg_fresh  # noqa: F401 (fixture)

NOW = datetime.now(timezone.utc)


def _search(db, name):
    s = Search(name=name)
    db.add(s)
    db.commit()
    return s


def _job(db, ext, **kw):
    # `clearance` and the pay columns are set directly: how they are read is tested elsewhere
    job = Job(external_id=ext, **{"company": "Acme", "title": ext, "url": f"https://acme.test/{ext}", "status": "new", **kw})
    db.add(job)
    db.commit()
    return job


def _seed(db):
    """One job per kind of pay, clearance, type, age and score state; returns {external id: job}."""
    db.add(Setting(key="dashboard_api_key", value=""))
    db.commit()
    rows = {
        "posted": dict(salary_min=150000, salary_max=180000, salary_source="posting", employment_type="fulltime",
                       clearance="secret", clearance_evidence="Active Secret required.", posted_at=NOW - timedelta(days=2),
                       best_cv_score=80, cv_scores={"r": 80}, best_cv="r"),
        "levels": dict(salary_min=200000, salary_max=None, salary_source="levels_fyi", employment_type="contract,fulltime",
                       clearance="ts_sci", posted_at=NOW - timedelta(days=20), best_cv_score=60, cv_scores={"r": 60}),
        "estimate": dict(salary_min=165000, salary_max=165000, salary_source="lca_estimate", employment_type="contract",
                         clearance="none_required", score_error="timeout"),
        "hourly": dict(pay_min=45, pay_max=60, pay_currency="USD", pay_period="hour", salary_source="unknown",
                       clearance="unspecified", cv_scores={"_skipped": "no_text_available"}),
        "silent": dict(salary_source="unknown"),
    }
    return {ext: _job(db, ext, **kw) for ext, kw in rows.items()}


def _names(client, query):
    resp = client.get(f"/api/jobs?{query}")
    assert resp.status_code == 200, resp.text
    return {j["title"] for j in resp.json()["jobs"]}


ALL = {"posted", "levels", "estimate", "hourly", "silent"}
FILTERS = [
    ("", ALL),
    ("salary_state=posted", {"posted", "levels", "hourly"}),
    ("salary_state=estimated", {"estimate"}),
    ("salary_state=unknown", {"silent"}),
    ("salary_state=posted,unknown", ALL - {"estimate"}),
    ("min_salary=170000", {"posted", "levels"}),
    ("min_salary=170000&include_unknown_salary=true", {"posted", "levels", "hourly", "silent"}),
    ("max_salary=160000", {"posted"}),
    ("max_salary=160000&include_unknown_salary=true", {"posted", "hourly", "silent"}),
    ("min_salary=160000&salary_state=posted", {"posted", "levels"}),
    ("employment_type=contract", {"levels", "estimate"}),
    ("employment_type=fulltime,unknown", {"posted", "levels", "hourly", "silent"}),
    ("clearance=secret", {"posted"}),
    ("clearance=any", {"posted", "levels", "hourly"}),
    ("clearance=none_required,unknown", {"estimate", "silent"}),
    ("posted_within=7", {"posted"}),
    ("posted_within=7,unknown", {"posted", "estimate", "hourly", "silent"}),
    ("posted_within=unknown", {"estimate", "hourly", "silent"}),
    ("posted_within=30", {"posted", "levels"}),
    ("score_state=scored", {"posted", "levels"}),
    ("score_state=failed", {"estimate"}),
    ("score_state=skipped", {"hourly"}),
    ("score_state=unscored", {"silent"}),
    ("score_state=unscored,failed", {"silent", "estimate"}),
    ("score_state=scoring", set()),
    ("possible_copy=true", set()),
    ("possible_copy=false", ALL),
]


@pytest.mark.parametrize("query,want", FILTERS)
def test_filters(api_client, test_db, query, want):
    _seed(test_db)
    assert _names(api_client, query) == want


@needs_pg
def test_the_same_filters_and_menus_on_postgres(pg_fresh):  # noqa: F811
    from fastapi.testclient import TestClient
    import backend.models.db as m
    from backend.main import app
    from backend.accounts.context import unscoped
    db = m.SessionLocal()
    with unscoped():
        owner = db.query(Account.id).filter(Account.role == "owner").scalar()
        db.query(Setting).filter(Setting.key == "dashboard_api_key").delete()
        db.commit()
    with use_account(owner):
        jobs = _seed(db)
        a, b = _search(db, "A"), _search(db, "B")
        note_sightings(db, [Seen("posted", "x", "net"), Seen("levels", "x")], a)
        note_sightings(db, [Seen("posted", "y")], b)
        db.commit()
        db.refresh(jobs["posted"])
        ids = str(a.id), str(b.id)
    client = TestClient(app)      # no lifespan: the database is this test's own
    for query, want in FILTERS:
        assert _names(client, query) == want, query
    assert _names(client, f"matched_search={ids[1]}") == _names(client, f"search_id={ids[1]}") == {"posted"}
    assert _names(client, f"matched_search={ids[1]},none") == ALL - {"levels"}
    facets = client.get("/api/jobs/facets").json()
    _facets_match_the_list(client, facets)
    assert client.get("/api/jobs/facets?score_state=stale,failed&clearance=any").status_code == 200
    db.close()


@pytest.mark.parametrize("query", ["salary_state=maybe", "employment_type=gig", "clearance=cosmic", "posted_within=soon",
                                   "posted_within=0", "posted_within=3,7", "score_state=great", "matched_search=abc"])
def test_a_value_no_filter_knows_is_a_422(api_client, test_db, query):
    _seed(test_db)
    for path in ("jobs", "jobs/facets", "jobs/companies/list", "jobs/sources/list", "jobs/verdicts/list"):
        assert api_client.get(f"/api/{path}?{query}").status_code == 422


def _facets_match_the_list(client, facets, base=""):
    dims = (("salary_states", "salary_state"), ("employment_types", "employment_type"), ("clearances", "clearance"),
            ("posted_bands", "posted_within"), ("score_states", "score_state"), ("possible_copies", "possible_copy"),
            ("searches", "matched_search"))
    for dim, param in dims:
        assert facets[dim], dim
        for row in facets[dim]:
            value = row.get("id", row["name"])
            total = client.get(f"/api/jobs?limit=0&{param}={value}&{base}").json()["total"]
            assert total == row["count"], (dim, row)


def test_every_menu_count_is_what_the_click_leaves(api_client, test_db):
    jobs = _seed(test_db)
    a = _search(test_db, "A")
    note_sightings(test_db, [Seen("posted", "x"), Seen("silent", "x")], a)
    test_db.commit()
    _facets_match_the_list(api_client, api_client.get("/api/jobs/facets").json())
    # a menu is counted without its own filter, the others with it
    data = api_client.get("/api/jobs/facets?salary_state=posted&clearance=secret").json()
    assert {r["name"]: r["count"] for r in data["salary_states"]} == {"posted": 1, "estimated": 0, "unknown": 0}
    assert {r["name"]: r["count"] for r in data["clearances"]}["any"] == 3
    assert [r["count"] for r in data["companies"]] == [1]
    assert data["searches"] == [{"id": str(a.id), "name": "A", "count": 1}, {"id": "none", "name": "none", "count": 0}]
    assert jobs["posted"].id


def test_the_menu_endpoints_take_the_filters(api_client, test_db):
    _seed(test_db)
    _job(test_db, "other", company="Beta", clearance="secret")
    assert api_client.get("/api/jobs/companies/list?clearance=secret&salary_state=unknown").json() == ["Beta"]
    assert api_client.get("/api/jobs/companies/list?counts=1&clearance=secret").json() == [
        {"name": "Acme", "count": 1}, {"name": "Beta", "count": 1}]


def test_a_row_states_its_facts(api_client, test_db):
    jobs = _seed(test_db)
    rows = {j["title"]: j for j in api_client.get("/api/jobs").json()["jobs"]}
    p = rows["posted"]
    assert p["pay"] == {"min": 150000, "max": 180000, "currency": "USD", "period": "year"}
    assert (p["salary_source"], p["salary_state"], p["employment_types"], p["score_state"]) == ("posting", "posted", ["fulltime"], "scored")
    assert p["clearance"] == {"level": "secret", "evidence": "Active Secret required."}
    assert p["posted_at"] and p["closes_at"] is None and p["matched_by"] == [] and p["possible_copy_of"] is None
    assert p["ats"] == p["apply_ats"]
    e = rows["estimate"]
    assert (e["pay"], e["salary_source"], e["salary_state"], e["score_state"], e["score_error"]) == (
        None, "lca_estimate", "estimated", "failed", "timeout")
    assert rows["hourly"]["pay"] == {"min": 45, "max": 60, "currency": "USD", "period": "hour"}
    assert rows["levels"]["pay"] == {"min": 200000, "max": None, "currency": "USD", "period": "year"}
    s = rows["silent"]
    assert (s["pay"], s["salary_state"], s["clearance"], s["employment_types"], s["score_state"]) == (None, "unknown", None, [], "unscored")
    one = api_client.get(f"/api/jobs/{jobs['posted'].id}").json()
    assert {k: one[k] for k in p if k != "in_flight"} == {k: p[k] for k in p if k != "in_flight"}
    patched = api_client.patch(f"/api/jobs/{jobs['posted'].id}", json={"seen": True}).json()
    assert patched["clearance"] == p["clearance"] and patched["score_state"] == "scored"


def test_who_found_a_job(api_client, test_db):
    _seed(test_db)
    a, b = _search(test_db, "Networks"), _search(test_db, "Cleared")
    note_sightings(test_db, [Seen("posted", "jobspy_indeed", "network engineer"), Seen("posted", "jobspy_linkedin", "sysadmin")], a)
    note_sightings(test_db, [Seen("posted", "freehire")], b)
    note_sightings(test_db, [Seen("posted", "freehire")], b)
    test_db.commit()
    row = next(j for j in api_client.get("/api/jobs").json()["jobs"] if j["title"] == "posted")
    assert [(m["source"], m["search_name"], m["query"], m["times_seen"]) for m in row["matched_by"]] == [
        ("jobspy_indeed", "Networks", "network engineer", 1), ("jobspy_linkedin", "Networks", "sysadmin", 1),
        ("freehire", "Cleared", None, 2)]
    assert set(row["matched_by"][0]) == {"source", "search_id", "search_name", "query", "first_seen_at", "last_seen_at", "times_seen"}
    assert _names(api_client, f"search_id={b.id}") == _names(api_client, f"matched_search={b.id}") == {"posted"}
    assert _names(api_client, "matched_search=none") == ALL - {"posted"}
    # the search is deleted, its term is still readable
    a_id = a.id
    assert api_client.delete(f"/api/searches/{a_id}").json() == {"deleted": True}
    row = next(j for j in api_client.get("/api/jobs").json()["jobs"] if j["title"] == "posted")
    gone = [m for m in row["matched_by"] if m["search_id"] is None]
    assert [(m["search_name"], m["query"]) for m in gone] == [(None, "network engineer"), (None, "sysadmin")]
    test_db.expire_all()
    assert test_db.query(JobSighting).filter(JobSighting.search_id == a_id).count() == 0


def test_what_found_a_hidden_copy_counts_for_the_job_it_repeats(api_client, test_db):
    test_db.add(Setting(key="dashboard_api_key", value=""))
    a, b = _search(test_db, "A"), _search(test_db, "B")
    link = "https://boards.greenhouse.io/acme/jobs/4012345"
    kept = _job(test_db, "kept", url=link, search_id=a.id)
    copy = _job(test_db, "copy", url="https://job-boards.greenhouse.io/acme/jobs/4012345", search_id=b.id)
    assert copy.duplicate_of == kept.id and copy.status == "ignored"
    note_sightings(test_db, [Seen("kept", "x")], a)
    note_sightings(test_db, [Seen("copy", "y")], b)
    test_db.commit()
    assert _names(api_client, f"status=new&search_id={b.id}") == {"kept"}
    row = api_client.get("/api/jobs?status=new").json()["jobs"][0]
    assert [(m["source"], m["search_name"]) for m in row["matched_by"]] == [("x", "A"), ("y", "B")]


def test_a_possible_repeat_names_the_job_it_may_repeat(api_client, test_db):
    from backend.tests.test_same_role import BODY
    test_db.add(Setting(key="dashboard_api_key", value=""))
    url = "https://acme.wd1.myworkdayjobs.com/x/job/Austin/Engineer_R-1000{}"
    from backend.scraper._shared.dedup import make_content_hash
    first, second = (_job(test_db, f"r{i}", title="Engineer", url=url.format(i), description=BODY, location="Austin, TX",
                          content_hash=make_content_hash("Acme", "Engineer")) for i in (1, 2))
    rows = {j["id"]: j for j in api_client.get("/api/jobs?status=new").json()["jobs"]}
    assert set(rows) == {str(first.id), str(second.id)}
    assert rows[str(second.id)]["possible_copy_of"] == {
        "id": str(first.id), "title": "Engineer", "company": "Acme", "location": "Austin, TX",
        "requisition_id": "R-10001", "status": "new"}
    assert rows[str(first.id)]["possible_copy_of"] is None
    assert [j["id"] for j in api_client.get("/api/jobs?possible_copy=true").json()["jobs"]] == [str(second.id)]


def test_a_running_score_shows_as_scoring(api_client, test_db, monkeypatch):
    import backend.analyzer.cv_scorer as cv_scorer
    import backend.job_monitor as mon
    jobs = _seed(test_db)
    run = types.SimpleNamespace(target_job_id=jobs["posted"].id, job_type="analyze_job", meta=None)
    tailoring = types.SimpleNamespace(target_job_id=jobs["levels"].id, job_type="tailor_resume", meta=None)
    monkeypatch.setattr(mon, "visible_running", lambda *a, **k: [run, tailoring])
    # a sweep holds its jobs until it ends, the ones it has already scored too
    monkeypatch.setattr(cv_scorer, "claimed_jobs", lambda: frozenset({jobs["silent"].id, jobs["levels"].id}))
    states = {j["title"]: j["score_state"] for j in api_client.get("/api/jobs").json()["jobs"]}
    assert states == {"posted": "scoring", "levels": "scored", "estimate": "failed", "hourly": "skipped", "silent": "scoring"}
    assert _names(api_client, "score_state=scoring") == {"posted", "silent"}
    assert {r["name"]: r["count"] for r in api_client.get("/api/jobs/facets").json()["score_states"]} == {
        "unscored": 0, "scoring": 2, "failed": 1, "scored": 1, "skipped": 1}


def test_a_stale_score(api_client, test_db, monkeypatch):
    jobs = _seed(test_db)
    for name in ("posted", "levels"):
        jobs[name].score_meta = {"r": {"depth": "light"}}
        jobs[name].best_cv = "r"
    test_db.commit()
    assert _names(api_client, "score_state=stale") == set(), "no reader for it: nothing is called stale"
    calls = []

    def reasons(_db, rows):
        calls.append(len(rows))
        return {j.id: {"r": ["posting_changed"]} for j in rows if j.title == "posted"}
    fake = types.ModuleType("backend.analyzer.score_meta")
    fake.stale_reasons_for = reasons
    monkeypatch.setitem(sys.modules, "backend.analyzer.score_meta", fake)
    states = {j["title"]: j["score_state"] for j in api_client.get("/api/jobs").json()["jobs"]}
    assert (states["posted"], states["levels"]) == ("stale", "scored") and calls == [2]
    assert _names(api_client, "score_state=stale") == {"posted"}
    assert _names(api_client, "score_state=stale,failed") == {"posted", "estimate"}
    assert _names(api_client, "score_state=scored") == {"posted", "levels"}
    data = api_client.get("/api/jobs/facets?score_state=stale").json()
    assert [r["count"] for r in data["companies"]] == [1]


def test_brief_rows_stay_light(api_client, test_db):
    _seed(test_db)
    note_sightings(test_db, [Seen("posted", "x")], _search(test_db, "A"))
    test_db.commit()
    rows = {j["title"]: j for j in api_client.get("/api/jobs?brief=1").json()["jobs"]}
    assert rows["posted"]["matched_by_count"] == 1 and "matched_by" not in rows["posted"]
    assert rows["posted"]["clearance"] == {"level": "secret"} and "benefits_evidence" not in rows["posted"]
    picked = api_client.get("/api/jobs?brief=1&fields=id,pay,score_state,matched_by_count").json()["jobs"][0]
    assert set(picked) == {"id", "pay", "score_state", "matched_by_count"}


def test_a_page_costs_the_same_queries_whatever_its_size(api_client, test_db):
    from sqlalchemy import event
    import backend.models.db as m
    test_db.add(Setting(key="dashboard_api_key", value=""))
    s = _search(test_db, "A")
    for i in range(60):
        _job(test_db, f"j{i}", description="Active Secret clearance required.")
    note_sightings(test_db, [Seen(f"j{i}", "x", q) for i in range(60) for q in ("a", "b")], s)
    test_db.commit()

    def queries(limit):
        seen = []
        listener = lambda *a: seen.append(a[2])  # noqa: E731
        event.listen(m.engine, "before_cursor_execute", listener)
        try:
            body = api_client.get(f"/api/jobs?limit={limit}").json()
        finally:
            event.remove(m.engine, "before_cursor_execute", listener)
        assert len(body["jobs"]) == limit and all(j["matched_by_count"] == 2 for j in body["jobs"])
        return len(seen)
    queries(1)
    assert queries(50) == queries(5) <= 14


def test_another_accounts_searches_and_sightings_never_show(api_client, test_db):
    _seed(test_db)
    member = Account(name="M", role="member")
    test_db.add(member)
    test_db.commit()
    with use_account(member.id):
        theirs = _search(test_db, "Secret plan")
        _job(test_db, "posted", clearance="secret")
        note_sightings(test_db, [Seen("posted", "x", "their words")], theirs)
        test_db.commit()
        their_search = theirs.id
    from backend.tests.r4_support import account_token
    owner = test_db.query(Account.id).filter(Account.role == "owner").scalar()
    api_client.headers["X-Account-Token"] = account_token(owner)
    for path in ("/api/jobs", "/api/jobs/facets", f"/api/jobs?matched_search={their_search}"):
        resp = api_client.get(path)
        body = resp.text
        assert resp.status_code == 200 and "their words" not in body and "Secret plan" not in body
    assert api_client.get(f"/api/jobs?matched_search={their_search}").json() == {"total": 0, "jobs": []}
    assert api_client.get("/api/jobs?clearance=secret").json()["total"] == 1


def test_an_unknown_search_id_matches_nothing(api_client, test_db):
    _seed(test_db)
    assert _names(api_client, f"matched_search={uuid.uuid4()}") == set()
