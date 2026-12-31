"""The API of a search with several terms: what is stored, how old clients fare, stop, cooldowns."""
import asyncio
import time

import pytest

from backend.accounts.context import use_account
from backend.models.db import Account, JobRun, ScrapeLog, Search, Setting
from backend.scraper._shared import cooldown, run_control
from backend.tests.test_search_groups import boards, _row  # noqa: F401


@pytest.fixture
def api(api_client, test_db):
    test_db.add(Setting(key="dashboard_api_key", value=""))
    test_db.commit()
    return api_client


def _create(api, **body):
    r = api.post("/api/searches", json={"name": "S", **body})
    assert r.status_code == 200, r.text
    return r.json()


def _patch(api, sid, status=200, **body):
    r = api.patch(f"/api/searches/{sid}", json=body)
    assert r.status_code == status, r.text
    return r.json()


def _on(*terms):
    return [{"term": t, "enabled": True} for t in terms]


# ── fields ───────────────────────────────────────────────────────────────────

def test_a_new_search_excludes_no_titles_and_has_no_list(api):
    row = _create(api, search_term='a, b OR "c"')
    assert row["title_exclude_keywords"] == []
    assert row["search_term"] == 'a, b OR "c"' and row["search_terms"] is None and row["job_types"] is None
    assert row["query_plan"] == {"terms": 1, "queries": 1, "notes": []}
    assert row["last_query_breakdown"] is None and row["cooldowns"] == []


def test_a_group_round_trips_and_mirrors_its_first_enabled_entries(api):
    row = _create(api, search_term="ignored", category=" Core  jobs ", priority=2, group_budget=80,
                  search_terms=[{"term": " Net  Eng ", "enabled": False}, "sysadmin", "SYSADMIN"],
                  job_types=["contract", "fulltime"], sources=["linkedin", "indeed"])
    assert row["search_terms"] == [{"term": "Net Eng", "enabled": False}, {"term": "sysadmin", "enabled": True}]
    assert (row["search_term"], row["job_type"], row["job_types"]) == ("sysadmin", "contract", ["contract", "fulltime"])
    assert (row["category"], row["priority"], row["group_budget"]) == ("Core jobs", 2, 80)
    assert row["query_plan"]["queries"] == 2 and "LinkedIn" in row["query_plan"]["notes"][0]
    listed = api.get("/api/searches?brief=1").json()[0]
    assert listed["search_terms"] == row["search_terms"] and "title_include_keywords" not in listed


def test_typed_text_is_taken_too(api):
    assert _create(api, search_terms='a, "b, c"\nd')["search_terms"] == _on("a", "b, c", "d")


def test_the_editor_can_ask_what_a_run_would_send_before_saving(api):
    q = {"terms": 3, "job_types": "fulltime,contract", "sources": "linkedin,indeed,direct"}
    plan = api.get("/api/searches/query-plan", params=q).json()
    # Indeed filters by both types; LinkedIn by none, so it is asked once per term.
    assert (plan["terms"], plan["queries"], plan["requests"]) == (3, 6, 9)
    assert len(plan["notes"]) == 1 and "LinkedIn" in plan["notes"][0]
    row = _create(api, search_terms=["a", "b", "c"], job_types=["fulltime", "contract"],
                  sources=["linkedin", "indeed", "direct"])
    assert {k: plan[k] for k in ("terms", "queries", "notes")} == row["query_plan"]
    assert plan["new_jobs_limit"] == 500
    assert api.get("/api/searches/query-plan", params={"terms": 25, "sources": "indeed",
                   "job_types": "fulltime,contract,parttime"}).json()["queries"] == 60
    assert api.get("/api/searches/query-plan").json()["requests"] == 0
    for bad in ({"terms": 26}, {"terms": 0}, {"job_types": "w2"}, {"sources": "nowhere"}):
        assert api.get("/api/searches/query-plan", params=bad).status_code == 422


def test_an_old_client_that_saves_everything_changes_nothing(api):
    row = _create(api, search_terms=["a", "b"], job_types=["fulltime", "contract"])
    after = _patch(api, row["id"], name="New name", search_term="a", job_type="fulltime")
    assert after["search_terms"] == _on("a", "b") and after["job_types"] == ["fulltime", "contract"]


def test_another_single_value_replaces_its_list_only(api):
    row = _create(api, search_terms=["a", "b"], job_types=["fulltime", "contract"])
    after = _patch(api, row["id"], search_term="x, y")
    assert (after["search_terms"], after["search_term"]) == (None, "x, y")
    assert after["job_types"] == ["fulltime", "contract"]
    after = _patch(api, row["id"], job_type="parttime")
    assert (after["job_types"], after["job_type"]) == (None, "parttime")


def test_the_list_wins_when_both_are_sent_and_null_ends_it(api):
    sid = _create(api, search_term="one")["id"]
    after = _patch(api, sid, search_terms=_on("p", "q"), search_term="other")
    assert (after["search_term"], after["search_terms"]) == ("p", _on("p", "q"))
    after = _patch(api, sid, search_terms=None)
    assert (after["search_term"], after["search_terms"]) == ("p", None)


@pytest.mark.parametrize("body,said", [
    ({"search_terms": ["a", " "]}, "Search term 2 is empty"),
    ({"search_terms": ["a\nb"]}, "line break"),
    ({"search_terms": ["x" * 201]}, "longer than 200"),
    ({"search_terms": [f"t{i}" for i in range(26)]}, "at most 25"),
    ({"search_terms": 5}, "must be a list"),
    ({"job_types": ["w2"]}, "Employment types"),
    ({"group_budget": 0}, "from 1 to 5000"),
    ({"priority": "high"}, "Priority"),
    ({"category": "x" * 61}, "at most 60"),
])
def test_a_bad_value_is_a_422_with_a_text_and_stores_nothing(api, body, said):
    r = api.post("/api/searches", json={"name": "bad", **body})
    assert r.status_code == 422 and said in r.json()["detail"]
    sid = _create(api, search_term="a")["id"]
    assert said in _patch(api, sid, 422, name="changed", **body)["detail"]
    rows = api.get("/api/searches").json()
    assert [(s["name"], s["search_term"]) for s in rows] == [("S", "a")]


def test_only_keyword_searches_have_lists(api):
    r = api.post("/api/searches", json={"name": "f", "search_mode": "freehire", "search_terms": ["a", "b"]})
    assert r.status_code == 422 and "keyword searches only" in r.json()["detail"]
    row = _create(api, search_terms=["a", "b"], job_types=["contract"], category="Core")
    after = _patch(api, row["id"], search_mode="freehire", search_terms=_on("a", "b"))
    assert after["search_terms"] is None and after["job_types"] is None and after["query_plan"] is None
    assert (after["search_term"], after["category"]) == ("a", "Core")


def test_the_list_is_ordered_by_priority_then_age(api):
    for name, priority in (("old", None), ("third", 9), ("first", 1), ("new", None)):
        _create(api, search_term="x", priority=priority)
        _patch(api, api.get("/api/searches").json()[-1]["id"] if priority is None else
               next(s["id"] for s in api.get("/api/searches").json() if s["priority"] == priority), name=name)
    assert [s["name"] for s in api.get("/api/searches").json()] == ["first", "third", "old", "new"]


def test_a_search_with_every_term_off_is_refused_with_the_reason(api):
    sid = _create(api, search_terms=[{"term": "a", "enabled": False}])["id"]
    r = api.post(f"/api/searches/{sid}/run")
    assert r.status_code == 409 and "turned off" in r.json()["detail"]
    r = api.post(f"/api/searches/{sid}/test")
    assert r.status_code == 400 and "turned off" in r.json()["detail"]


def test_a_copy_for_another_account_takes_the_group_and_no_history(api, test_db):
    from backend.accounts.admin import clone_search
    row = _create(api, search_terms=["a", "b"], job_types=["contract"], group_budget=9, category="Core", priority=4)
    test_db.add(ScrapeLog(search_id=row["id"], source="jobspy", query_breakdown={"totals": {}, "queries": [], "notes": []}))
    member = Account(name="Partner", role="member")
    test_db.add(member)
    test_db.commit()
    with use_account(member.id):
        new_id = clone_search(test_db, row["id"])
        copy = test_db.query(Search).filter(Search.id == new_id).one()
        assert (copy.search_terms, copy.job_types, copy.group_budget, copy.category, copy.priority) == (
            _on("a", "b"), ["contract"], 9, "Core", 4)
        assert copy.account_id == member.id and copy.last_run_at is None
        assert test_db.query(ScrapeLog).count() == 0


# ── Test ─────────────────────────────────────────────────────────────────────

def test_a_group_test_is_polled_and_stores_nothing(api, test_db, boards):  # noqa: F811
    from backend.models.db import Job
    boards.rows = {"a": [_row("indeed", 1)], "b": [_row("indeed", 1), _row("linkedin", 2)]}
    sid = _create(api, search_terms=["a", "b"], sources=["indeed", "linkedin"])["id"]
    r = api.post(f"/api/searches/{sid}/test")
    assert r.status_code == 202
    for _ in range(200):
        got = api.get(f"/api/searches/test-result/{r.json()['run_id']}")
        if got.status_code == 200:
            break
        time.sleep(0.02)
    out = got.json()
    assert [(j["url"][-1], j["matched_queries"]) for j in out["jobs"]] == [("1", ["a", "b"]), ("2", ["b"])]
    totals = out["query_breakdown"]["totals"]
    assert (totals["fetched"], totals["unique"], totals["duplicate"], totals["new"]) == (3, 2, 1, 2)
    test_db.expire_all()
    assert test_db.query(Job).count() == 0 and test_db.query(ScrapeLog).count() == 0
    assert test_db.query(Search).one().last_run_at is None


def test_a_one_query_group_test_answers_at_once(api, boards):  # noqa: F811
    boards.rows = {"a": [_row("indeed", 1)]}
    sid = _create(api, search_terms=[{"term": "a", "enabled": True}, {"term": "b", "enabled": False}])["id"]
    r = api.post(f"/api/searches/{sid}/test")
    assert r.status_code == 200 and r.json()["raw_count"] == 1 and "query_breakdown" not in r.json()


# ── cooldowns ────────────────────────────────────────────────────────────────

def test_waiting_boards_are_listed_for_all_and_per_search(api):
    until = cooldown.refused("linkedin", 429)
    cooldown.refused("trulyremote", 403)
    kw = _create(api, search_term="a", sources=["linkedin", "indeed"])
    other = _create(api, search_term="a", sources=["indeed"])
    entry = {"source": "linkedin", "label": "LinkedIn", "until": until.isoformat(), "reason": "HTTP 429"}
    assert kw["cooldowns"] == [entry] and other["cooldowns"] == []
    rows = {s["id"]: s for s in api.get("/api/searches").json()}
    assert rows[kw["id"]]["cooldowns"] == [entry] and rows[other["id"]]["cooldowns"] == []
    health = api.get("/api/searches/source-health").json()["cooldowns"]
    assert [(c["source"], c["label"]) for c in health] == [("linkedin", "LinkedIn"), ("trulyremote", "TrulyRemoteWork.com")]


# ── stop ─────────────────────────────────────────────────────────────────────

def test_stop_ends_the_run_of_that_search_only(api):
    sid, other = _create(api, search_term="a")["id"], _create(api, search_term="b")["id"]
    assert api.post(f"/api/searches/{sid}/stop").json()["detail"] == "not_running"
    with run_control.running(sid) as control:
        assert api.post(f"/api/searches/{other}/stop").status_code == 409
        r = api.post(f"/api/searches/{sid}/stop")
        assert r.status_code == 202 and r.json()["status"] == "stopping" and control.stopped
        r = api.post(f"/api/searches/{sid}/run")
        assert r.status_code == 409 and r.json()["detail"] == "search_running"
    assert api.post("/api/searches/not-an-id/stop").status_code == 404


def test_another_accounts_run_cannot_be_stopped(test_db):
    from fastapi import HTTPException
    from backend.api.routes_searches import stop_search
    member = Account(name="Partner", role="member")
    test_db.add(member)
    test_db.commit()
    with use_account(member.id):
        theirs = Search(name="T", search_mode="keyword", search_term="a", sources=["indeed"])
        test_db.add(theirs)
        test_db.commit()
        sid = str(theirs.id)
    with run_control.running(sid) as control:
        with pytest.raises(HTTPException) as e:
            stop_search(sid, db=test_db)
        assert e.value.status_code == 404 and not control.stopped


@pytest.mark.asyncio
async def test_a_queued_run_that_is_stopped_asks_nothing(test_db, boards):  # noqa: F811
    """One scrape runs at a time; a second search waits its turn and can be stopped there."""
    from backend import job_monitor as jm
    from backend.api.routes_searches import stop_search, trigger_search
    s = Search(name="Q", search_mode="keyword", search_term="a", sources=["indeed"])
    test_db.add(s)
    test_db.commit()
    jm.reset_limiter("scraping")
    busy, done = asyncio.Event(), asyncio.Event()

    async def _other_scrape():
        async with jm.get_limiter("scraping"):
            busy.set()
            await done.wait()
    other = asyncio.create_task(_other_scrape())
    await busy.wait()
    await trigger_search(str(s.id), db=test_db)
    run = jm.is_running("search_run", str(s.id))
    while not run.waiting:
        await asyncio.sleep(0)
    assert stop_search(str(s.id), db=test_db)["status"] == "stopping"
    done.set()
    await asyncio.wait_for(asyncio.gather(other, run.task), 10)
    assert boards.calls == [] and run.error is None
    test_db.expire_all()
    assert "stopped" in test_db.query(JobRun).one().result_summary
    # the wish to stop is spent: the next run runs
    await trigger_search(str(s.id), db=test_db)
    await asyncio.wait_for(jm.is_running("search_run", str(s.id)).task, 10)
    assert len(boards.calls) == 1
    jm.reset_limiter("scraping")
