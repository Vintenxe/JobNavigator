"""A keyword search with several terms: one run, each posting stored and scored once, every term
and board that found it kept, and a board that refuses left alone. Fixtures only, no network."""
import asyncio
import json
import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone

import pytest

from backend.accounts.context import unscoped, use_account
from backend.models.db import Account, Job, JobSighting, ScrapeLog, Search, Setting, SourceCooldown
from backend.scraper import orchestrator as orch
from backend.scraper._shared import cooldown, run_control
from backend.scraper.sources import jobspy as js

LONG = "An ordinary job description about routers and switches. " * 3
LIMITED = "response status code 429 (blocked: use a proxy)"


def _row(site, n, title="Network Engineer", company="Acme", **kw):
    return {"id": f"{site[:2]}-{n}", "site": site, "title": title, "company": company,
            "job_url": f"https://{site}.test/jobs/{n}", "description": LONG, "location": "Austin, TX, USA",
            "min_amount": None, "max_amount": None, "interval": None, "currency": None, "job_type": None,
            "date_posted": None, **kw}


class Boards:
    """A stand-in for jobspy.scrape_jobs: `rows[term]` are the postings of a term, `errors[term]`
    the boards that fail for it."""

    def __init__(self):
        self.calls, self.rows, self.errors, self.before = [], {}, {}, None

    def __call__(self, **kw):
        import pandas as pd
        self.calls.append(kw)
        if self.before:
            self.before(kw)
        term = kw["search_term"]
        failed = {b: e for b, e in self.errors.get(term, {}).items() if b in kw["site_name"]}
        rows = [r for r in self.rows.get(term, []) if r["site"] in kw["site_name"]]
        rows = [r for r in rows if kw["job_type"] in (r.get("_types") or [kw["job_type"]])]
        df = pd.DataFrame([{k: v for k, v in r.items() if k != "_types"} for r in rows])
        df.attrs = {"errors": failed, "warnings": {}}
        return df

    @property
    def asked(self):
        return [(c["search_term"], c["job_type"], tuple(c["site_name"])) for c in self.calls]


@pytest.fixture
def boards(monkeypatch):
    import jobspy
    import backend.analyzer.h1b_checker as h1b
    import backend.scraper._shared.employer_text as employer_text

    async def _nothing(*a, **kw):
        return {}

    async def _none_filled(todo, *a, **kw):
        return 0
    fake = Boards()
    monkeypatch.setattr(jobspy, "scrape_jobs", fake)
    monkeypatch.setattr(h1b, "resolve_company_h1b", _nothing)
    monkeypatch.setattr(employer_text, "missing_descriptions", _none_filled)
    return fake


def _search(db, terms=("a", "b", "c"), name="Group", **kw):
    kw.setdefault("sources", ["indeed", "linkedin"])
    if terms is not None:
        kw.setdefault("search_terms", [{"term": t, "enabled": True} for t in terms])
        kw.setdefault("search_term", terms[0])
    s = Search(name=name, search_mode="keyword", active=True, **kw)
    db.add(s)
    db.commit()
    return s


async def _run(search):
    return await orch._run_search_by_id(str(search.id))


def _log(db, search):
    db.expire_all()
    return db.query(ScrapeLog).filter(ScrapeLog.search_id == search.id).order_by(ScrapeLog.ran_at.desc()).first()


def _entry(log, term, source, job_type=None):
    return next(e for e in log.query_breakdown["queries"]
                if e["term"] == term and e["source"] == source and job_type in (None, e["job_type"]))


def _overlapping(boards):
    """Seven rows, four postings: 1 is found by all three terms, 2 by two."""
    boards.rows = {"a": [_row("indeed", 1), _row("indeed", 2), _row("linkedin", 9)],
                   "b": [_row("indeed", 1), _row("indeed", 2)],
                   "c": [_row("indeed", 3), _row("indeed", 1)]}


@pytest.fixture
def scorer(test_db, monkeypatch):
    """The real scoring sweep with a stand-in for the model call; returns the job ids it scored."""
    from backend.analyzer import cv_scorer
    from backend.models.db import Resume
    test_db.add(Resume(name="CV", is_base=True, json_data={"summary": "Network engineer"}))
    test_db.commit()
    scored = []

    async def fake(job, cv_texts, db=None, depth="light", preloaded_text=None):
        scored.append(str(job.id))
        return {"scores": {k: 80 for k in cv_texts}, "best_cv": next(iter(cv_texts))}

    monkeypatch.setattr(cv_scorer, "score_job_sync", fake)
    return scored


# ── one run ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_overlapping_terms_store_and_score_each_posting_once(test_db, boards, scorer):
    _overlapping(boards)
    search = _search(test_db, auto_scoring_depth="light")
    result = await _run(search)

    jobs = {j.url.rsplit("/", 1)[1]: j for j in test_db.query(Job).all()}
    assert set(jobs) == {"1", "2", "3", "9"} and result["new_jobs"] == 4
    assert sorted(scorer) == sorted(str(j.id) for j in jobs.values())
    found = {}
    for s in test_db.query(JobSighting).all():
        found.setdefault(s.job_id, set()).add((s.source, s.query))
    assert found[jobs["1"].id] == {("jobspy_indeed", t) for t in "abc"}
    assert found[jobs["2"].id] == {("jobspy_indeed", "a"), ("jobspy_indeed", "b")}
    assert found[jobs["9"].id] == {("jobspy_linkedin", "a")}

    log = _log(test_db, search)
    totals = log.query_breakdown["totals"]
    assert totals == {"terms": 3, "queries": 3, "requested": 300, "fetched": 7, "unique": 4, "new": 4,
                      "known": 0, "duplicate": 3, "filtered": 0, "over_budget": 0, "failed": 0}
    assert [e["new"] for e in log.query_breakdown["queries"]] == [2, 1, 0, 0, 1, 0]
    assert _entry(log, "b", "linkedin")["status"] == "empty"
    assert log.source_breakdown == {"indeed": {"seen": 3, "new": 3, "returned": 6},
                                    "linkedin": {"seen": 1, "new": 1, "returned": 1}}
    assert (log.jobs_found, log.new_jobs, log.error) == (4, 4, None)
    line = orch.summarize_search_run("Group", result)
    assert line == "Group - 4 seen, +4 new (3 terms, 3 queries, 3 duplicates)"


@pytest.mark.asyncio
async def test_running_again_adds_and_scores_nothing_also_after_a_restart(test_db, boards, scorer):
    from backend.analyzer import cv_scorer
    from backend.scraper.targets import reset_shared_fetches
    _overlapping(boards)
    search = _search(test_db, auto_scoring_depth="light")
    await _run(search)
    job = test_db.query(Job).filter(Job.url.like("%/1")).one()
    job.saved, job.status = True, "applied"
    test_db.commit()
    before = {j.id: (j.status, j.cv_scores) for j in test_db.query(Job).all()}
    scorer.clear()
    for restart in (False, True):
        if restart:      # everything this process remembers
            reset_shared_fetches()
            run_control._active.clear()
            cv_scorer._sweep_claims.clear()
        result = await _run(search)
        await cv_scorer.analyze_unscored_jobs(status="new")
        test_db.expire_all()
        assert result["new_jobs"] == 0 and scorer == []
        assert {j.id: (j.status, j.cv_scores) for j in test_db.query(Job).all()} == before
        totals = _log(test_db, search).query_breakdown["totals"]
        assert (totals["known"], totals["unique"]) == (4, 4)
    assert {s.times_seen for s in test_db.query(JobSighting).all()} == {3}
    assert test_db.query(Job).filter(Job.saved.is_(True)).count() == 1


@pytest.mark.asyncio
async def test_a_refused_board_is_not_asked_again_and_the_rest_goes_on(test_db, boards):
    _overlapping(boards)
    boards.errors = {"a": {"linkedin": LIMITED}}
    boards.rows["a"] = [_row("indeed", 1), _row("linkedin", 9)]     # one page came before the 429
    search = _search(test_db)
    result = await _run(search)

    assert boards.asked == [("a", "fulltime", ("indeed", "linkedin")),
                            ("b", "fulltime", ("indeed",)), ("c", "fulltime", ("indeed",))]
    assert result["new_jobs"] == 4 and result["error"] is None
    log = _log(test_db, search)
    assert [_entry(log, t, "linkedin")["status"] for t in "abc"] == ["failed", "cooldown", "cooldown"]
    assert _entry(log, "a", "linkedin")["error"] == "429" and "HTTP 429" in _entry(log, "b", "linkedin")["error"]
    assert _entry(log, "b", "indeed")["status"] == "ok"
    assert log.query_breakdown["totals"]["failed"] == 1
    assert log.source_breakdown["linkedin"]["error"] == "429" and log.is_warning
    # the next run and another account's run leave the board alone too
    boards.calls.clear()
    await _run(search)
    assert {c for _, _, c in boards.asked} == {("indeed",)}


@pytest.mark.parametrize("status,starts", [(403, True), (406, False), (500, False)])
@pytest.mark.asyncio
async def test_which_answers_end_the_asking(test_db, boards, status, starts):
    boards.errors = {t: {"indeed": f"response status code {status}"} for t in "ab"}
    search = _search(test_db, "ab", sources=["indeed", "google"])
    await _run(search)
    assert bool(cooldown.cooling(["indeed"])) is starts
    again = "indeed" in boards.calls[1]["site_name"]
    assert again is (status == 500)


@pytest.mark.asyncio
async def test_a_one_query_search_also_leaves_a_waiting_board_alone(test_db, boards):
    cooldown.refused("linkedin", 429)
    boards.rows = {"x": [_row("indeed", 1), _row("linkedin", 2)]}
    search = _search(test_db, None, search_term="x")
    result = await _run(search)
    assert boards.asked == [("x", "fulltime", ("indeed",))]
    log = _log(test_db, search)
    assert result["new_jobs"] == 1 and log.query_breakdown is None and log.is_warning
    assert log.source_breakdown["linkedin"]["error"].startswith("waiting until")
    assert orch.empty_sources(log.source_breakdown) == []
    # every board waiting: nothing is asked at all
    cooldown.refused("indeed", 403)
    boards.calls.clear()
    await _run(search)
    assert boards.calls == []


@pytest.mark.asyncio
async def test_a_board_that_answers_ends_its_row_of_refusals(test_db, boards):
    cooldown.refused("indeed", 429, None, datetime.now(timezone.utc) - timedelta(days=3))
    assert test_db.query(SourceCooldown).count() == 1
    await _run(_search(test_db, None, search_term="x"))
    assert test_db.query(SourceCooldown).count() == 0


@pytest.mark.asyncio
async def test_a_run_whose_every_query_fails_says_so_without_the_terms(test_db, boards):
    leaky = "HTTPSConnectionPool(host='indeed.test', port=443): Max retries exceeded with url: /s?q=topsecret"
    boards.errors = {t: {"indeed": leaky, "linkedin": LIMITED} for t in ("topsecret one", "topsecret two")}
    search = _search(test_db, ("topsecret one", "topsecret two"))
    await _run(search)
    log = _log(test_db, search)
    assert log.error.startswith("Every query failed: ") and "LinkedIn: 429" in log.error
    assert "topsecret" not in log.error + json.dumps(log.source_breakdown)

    boards.errors = {}
    for b in ("indeed", "linkedin"):
        cooldown.refused(b, 403)
    await _run(search)
    assert _log(test_db, search).error.startswith("No board was asked")


@pytest.mark.asyncio
async def test_an_empty_run_is_neither_failed_nor_waiting(test_db, boards):
    search = _search(test_db, "ab")
    await _run(search)
    log = _log(test_db, search)
    assert log.error is None and log.is_warning
    assert {e["status"] for e in log.query_breakdown["queries"]} == {"empty"}


@pytest.mark.asyncio
async def test_a_query_that_raises_leaves_the_others_their_results(test_db, boards):
    _overlapping(boards)

    def _boom(kw):
        if kw["search_term"] == "b":
            raise ValueError("Invalid search_term: 'b'")
    boards.before = _boom
    search = _search(test_db)
    result = await _run(search)
    assert result["new_jobs"] == 4 and result["error"] is None
    assert _entry(_log(test_db, search), "b", "indeed")["error"] == "the request failed (ValueError)"


# ── employment types ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_two_types_ask_only_boards_that_filter_and_store_what_the_row_states(test_db, boards):
    boards.rows = {"a": [_row("indeed", 1, job_type="fulltime, contract"),
                         _row("indeed", 2, job_type="contract", _types=["contract"]),
                         _row("linkedin", 3)]}
    search = _search(test_db, "a", job_types=["fulltime", "contract"], job_type="fulltime")
    await _run(search)
    assert boards.asked == [("a", "fulltime", ("indeed", "linkedin")), ("a", "contract", ("indeed",))]
    types = {j.url.rsplit("/", 1)[1]: j.employment_type for j in test_db.query(Job).all()}
    assert types == {"1": "contract,fulltime", "2": "contract", "3": None}
    log = _log(test_db, search)
    assert _entry(log, "a", "linkedin")["job_type"] is None
    assert "LinkedIn" in log.query_breakdown["notes"][0] and "unverified" in log.query_breakdown["notes"][0]
    assert "w-2" not in json.dumps(log.query_breakdown).lower()


# ── budget ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_the_group_limit_is_shared_by_the_terms_and_reported(test_db, boards):
    boards.rows = {"a": [_row("indeed", i, f"A{i}") for i in range(10)],
                   "b": [_row("indeed", 100 + i, f"B{i}") for i in range(3)],
                   "c": [_row("indeed", 200, "C0")]}
    search = _search(test_db, group_budget=6)
    result = await _run(search)
    titles = {j.title for j in test_db.query(Job).all()}
    assert result["new_jobs"] == 6 and titles == {"A0", "A1", "A2", "B0", "B1", "C0"}
    log = _log(test_db, search)
    totals = log.query_breakdown["totals"]
    assert (totals["over_budget"], totals["unique"], totals["new"]) == (8, 14, 6)
    assert any("8 new postings were left for the next run" in n for n in log.query_breakdown["notes"])
    # what was left out is not lost: the next run adds it
    assert (await _run(search))["new_jobs"] == 6
    assert (await _run(search))["new_jobs"] == 2


@pytest.mark.asyncio
async def test_the_default_limit_binds_groups_only(test_db, boards, monkeypatch):
    monkeypatch.setattr(js, "DEFAULT_GROUP_BUDGET", 2)
    boards.rows = {"a": [_row("indeed", i) for i in range(5)]}
    assert (await _run(_search(test_db, None, search_term="a")))["new_jobs"] == 5
    boards.rows = {"a": [_row("indeed", 10 + i) for i in range(5)]}
    assert (await _run(_search(test_db, "ab")))["new_jobs"] == 2


@pytest.mark.asyncio
async def test_a_stored_number_of_results_is_bounded_when_asking(test_db, boards):
    search = _search(test_db, None, search_term="a", results_wanted=10**9)
    await _run(search)
    assert boards.calls[0]["results_wanted"] == 1000
    test_db.refresh(search)
    assert search.results_wanted == 10**9


# ── filters: the run and the Test ────────────────────────────────────────────

def _filter_fixture(db, boards, terms):
    db.add_all([Setting(key="title_exclude_global", value='["director"]'),
                Setting(key="company_exclude_global", value='["Blocked Inc"]'),
                Setting(key="body_exclusion_phrases", value='["no sponsorship"]')])
    db.commit()
    rows = [_row("indeed", 1), _row("indeed", 2, "Junior Network Engineer"), _row("indeed", 3, "Cook"),
            _row("indeed", 4, company="Blocked Inc"), _row("indeed", 5, company="Own Blocked"),
            _row("indeed", 6, "Network Engineering Director"),
            _row("indeed", 7, description=LONG + " No Sponsorship offered."),
            _row("linkedin", 8, description=None), _row("indeed", 9, "Director, Network", "Blocked Inc"),
            _row("indeed", 10, "Senior Network Engineer", None)]
    boards.rows = {"a": rows[:6], "b": rows[4:], "": []}
    if len(terms) == 1:
        boards.rows = {"a": rows}


@pytest.mark.parametrize("terms", ["a", "ab"])
@pytest.mark.asyncio
async def test_the_run_keeps_exactly_what_the_test_shows(test_db, boards, terms):
    from backend.api.routes_searches import _test_results, test_search
    _filter_fixture(test_db, boards, terms)
    search = _search(test_db, terms, title_include_keywords=["network"], title_exclude_keywords=["junior"],
                     company_exclude=["Own Blocked"])
    out = await test_search(str(search.id), db=test_db)
    if len(terms) > 1:
        run_id = json.loads(out.body)["run_id"]
        assert out.status_code == 202
        while _test_results[run_id]["status"] == "running":
            await asyncio.sleep(0.01)
        out = _test_results[run_id]["result"]
    assert test_db.query(Job).count() == 0 and test_db.query(ScrapeLog).count() == 0
    shown = {j["url"]: j for j in out["jobs"]}
    assert {u.rsplit("/", 1)[1]: j["reason"] for u, j in shown.items() if not j["kept"]} == {
        "2": "Excluded by: junior", "3": "No match for: network", "4": "Company excluded (global): blocked inc",
        "5": "Company excluded: own blocked", "6": "[Global] Excluded by: director",
        "7": "Body exclusion: no sponsorship", "9": "Company excluded (global): blocked inc"}
    unchecked = shown["https://linkedin.test/jobs/8"]
    assert unchecked["kept"] and not unchecked["body_checked"] and out["body_unchecked_count"] == 1

    await _run(search)
    rows = test_db.query(Job).all()
    assert {j.url for j in rows if j.status == "new"} == {u for u, j in shown.items() if j["kept"]}
    ignored = [j for j in rows if j.status == "ignored"]
    assert {j.url.rsplit("/", 1)[1] for j in ignored} == {"2", "3", "6", "9"}    # every title list, no other layer
    assert {j.ignored_reason for j in ignored} == {"filter"} and all(j.content_hash is None for j in ignored)
    if len(terms) > 1:
        mine, theirs = out["query_breakdown"]["totals"], _log(test_db, search).query_breakdown["totals"]
        assert mine == {**theirs, "requested": mine["requested"]} and mine["filtered"] == 7
        assert shown["https://indeed.test/jobs/6"]["matched_queries"] == ["a", "b"]
        assert out["config"]["search_terms"] == ["a", "b"] and "at most 25 results" in out["preview_note"]
        assert {c["results_wanted"] for c in boards.calls} == {25, 50}
    else:
        assert "query_breakdown" not in out and "matched_queries" not in out["jobs"][0]


@pytest.mark.asyncio
async def test_a_job_one_search_filtered_returns_with_its_checks_when_another_keeps_it(test_db, boards):
    boards.rows = {"a": [_row("indeed", 1, "Junior Engineer", min_amount=90000, max_amount=120000, currency="USD",
                              interval="yearly")], "b": []}
    strict = _search(test_db, "ab", "Strict", title_exclude_keywords=["junior"])
    assert (await _run(strict))["new_jobs"] == 0
    wide = _search(test_db, "ab", "Wide")
    result = await _run(wide)
    test_db.expire_all()
    job = test_db.query(Job).one()
    assert result["new_jobs"] == 1 and job.status == "new" and job.ignored_reason is None
    assert (job.salary_min, job.salary_max, job.salary_source) == (90000, 120000, "posting") and job.content_hash
    totals = _log(test_db, wide).query_breakdown["totals"]
    assert (totals["new"], totals["known"]) == (1, 0)
    assert (await _run(strict))["new_jobs"] == 0      # the strict search takes nothing back


@pytest.mark.asyncio
async def test_a_returning_job_must_pass_the_body_phrases(test_db, boards):
    boards.rows = {"a": [_row("indeed", 1, "Junior Engineer", description=LONG)]}
    await _run(_search(test_db, "ab", "Strict", title_exclude_keywords=["junior"]))
    test_db.add(Setting(key="body_exclusion_phrases", value='["routers and switches"]'))
    test_db.commit()
    assert (await _run(_search(test_db, "ab", "Wide")))["new_jobs"] == 0
    test_db.expire_all()
    assert test_db.query(Job).one().status == "ignored"


# ── facts ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("country,location,pay,yearly,stated", [
    ("usa", "Austin, TX, USA", ("yearly", 90000, 120000, "USD"), (90000, 120000), (90000, "USD", "year")),
    ("usa", "Austin, TX", ("yearly", 90000, None, None), (90000, None), (90000, None, "year")),
    ("usa", "Austin, TX", ("yearly", 90000, None, "UNSPECIFIED"), (90000, None), (90000, None, "year")),
    ("usa", "Toronto, ON, Canada", ("yearly", 90000, None, None), (None, None), (90000, None, "year")),
    ("canada", "Toronto", ("yearly", 90000, 95000, "CAD"), (None, None), (90000, "CAD", "year")),
    ("canada", "Toronto", ("yearly", 90000, None, None), (None, None), (90000, None, "year")),
    ("usa", "Remote", ("yearly", 90000, None, "EUR"), (None, None), (90000, "EUR", "year")),
    ("usa", "Austin, TX", ("hourly", 45, 60, "USD"), (None, None), (45, "USD", "hour")),
])
def test_pay_keeps_its_currency_and_period(test_db, boards, country, location, pay, yearly, stated):
    interval, low, high, currency = pay
    boards.rows = {"a": [_row("indeed", 1, location=location, interval=interval, min_amount=low, max_amount=high,
                              currency=currency, date_posted=date(2027, 1, 2), description=None)]}
    js._run_sync(_search(test_db, None, search_term="a", country=country))
    job = test_db.query(Job).one()
    assert (job.salary_min, job.salary_max) == yearly
    assert (job.pay_min, job.pay_currency, job.pay_period) == stated
    assert job.posted_at.date() == date(2027, 1, 2)
    sighting = test_db.query(JobSighting).one()
    assert (sighting.query, sighting.source_job_id) == ("a", "in-1")


def test_the_test_shows_foreign_pay_in_its_currency():
    assert js._pay_text(_row("indeed", 1, min_amount=90000.0, max_amount=95000.0)) == "$90,000 – $95,000"
    assert js._pay_text(_row("indeed", 1, min_amount=90000.0, currency="CAD")) == "CAD 90,000"
    assert js._pay_text(_row("indeed", 1, min_amount=float("nan"))) is None


# ── accounts ─────────────────────────────────────────────────────────────────

@pytest.fixture
def member(test_db):
    b = Account(name="Partner", role="member")
    test_db.add(b)
    test_db.commit()
    return b.id


@pytest.mark.asyncio
async def test_accounts_share_the_queries_they_have_in_common_and_nothing_else(test_db, boards, member):
    _overlapping(boards)
    owner = test_db.query(Account).filter(Account.role == "owner").one().id
    _search(test_db, "ab", "Mine", title_exclude_keywords=["network"])
    with use_account(member):
        _search(test_db, "bc", "Theirs")
        _search(test_db, None, "Theirs, one term", search_term="A")
    await orch.run_all(force=True)
    assert sorted(t for t, _, _ in boards.asked) == ["a", "b", "c"], "b and a are fetched once for both"
    with unscoped():
        test_db.expire_all()
        jobs = [(j.account_id, j.status) for j in test_db.query(Job).all()]
        assert {s for a, s in jobs if a == owner} == {"ignored"}
        assert {s for a, s in jobs if a == member} == {"new"}
        for s in test_db.query(JobSighting).all():
            job = test_db.query(Job).filter(Job.id == s.job_id).one()
            assert job.account_id == s.account_id
            assert (s.query in ("a", "b")) if s.account_id == owner else (s.query in ("b", "c", "A"))
        logs = test_db.query(ScrapeLog).all()
        assert len(logs) == 3
        for log in logs:
            if log.account_id == owner:
                assert {e["term"] for e in log.query_breakdown["queries"]} == {"a", "b"}


@pytest.mark.asyncio
async def test_a_refusal_seen_by_one_account_spares_the_other(test_db, boards, member):
    boards.errors = {"a": {"linkedin": LIMITED}}
    await _run(_search(test_db, "ab"))
    boards.calls.clear()
    with use_account(member):
        theirs = _search(test_db, "xy", "Theirs")
        await _run(theirs)
    assert all(c == ("indeed",) for _, _, c in boards.asked)


@pytest.mark.asyncio
async def test_each_accounts_priority_orders_its_own_searches(test_db, boards, member):
    _search(test_db, None, "o1", search_term="o1")
    with use_account(member):
        _search(test_db, None, "m1", search_term="m1")
        _search(test_db, None, "m2", search_term="m2", priority=1)
    _search(test_db, None, "o2", search_term="o2", priority=5)
    _search(test_db, None, "o3", search_term="o3", priority=2)
    await orch.run_all(force=True)
    assert [t for t, _, _ in boards.asked] == ["o3", "m2", "m1", "o2", "o1"]


# ── stop, timeout, overlap ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_stopped_run_keeps_what_it_fetched_and_asks_no_more(test_db, boards):
    _overlapping(boards)
    search = _search(test_db)
    boards.before = lambda kw: run_control.active(search.id).stop()
    result = await _run(search)
    assert len(boards.calls) == 1 and result["new_jobs"] == 3 and result["stopped"]
    log = _log(test_db, search)
    assert [_entry(log, t, "indeed")["status"] for t in "abc"] == ["ok", "skipped", "skipped"]
    assert "2 of 3 queries were not asked" in log.query_breakdown["notes"][-1]
    assert not log.is_warning and log.error is None
    assert orch.summarize_search_run("Group", result).endswith("· stopped")
    assert run_control.active(search.id) is None


@pytest.mark.asyncio
async def test_linkedin_pages_are_not_read_after_a_refusal_nor_after_a_stop(test_db, boards, monkeypatch):
    import backend.scraper._shared.employer_text as employer_text
    asked = []

    async def _pages(todo, *a, **kw):
        asked.append(len(todo))
        todo[0]["description"] = LONG
        run_control.active(search.id).stop()
        await asyncio.sleep(60)
    monkeypatch.setattr(employer_text, "missing_descriptions", _pages)
    boards.rows = {"a": [_row("linkedin", 1, description=None), _row("linkedin", 2, description=None)]}
    search = _search(test_db, None, search_term="a")
    assert (await _run(search))["new_jobs"] == 2 and asked == [2]
    assert sorted(bool(j.description) for j in test_db.query(Job).all()) == [False, True]
    boards.rows = {"a": [_row("linkedin", 3, description=None)]}
    boards.errors = {"a": {"linkedin": LIMITED}}
    assert (await _run(search))["new_jobs"] == 1 and asked == [2]


@pytest.mark.asyncio
async def test_a_run_that_timed_out_stores_nothing_afterwards(test_db, boards, monkeypatch):
    """The thread used to go on and add jobs to a run already reported as failed."""
    _overlapping(boards)
    search = _search(test_db)
    release, left = threading.Event(), threading.Event()
    boards.before = lambda kw: release.wait(10)
    real = js._run_sync

    def _watched(*a, **kw):
        try:
            return real(*a, **kw)
        finally:
            left.set()
    monkeypatch.setattr(js, "_run_sync", _watched)
    monkeypatch.setattr(orch, "search_timeout_minutes", lambda: 0.003)
    with pytest.raises(RuntimeError, match="did not finish"):
        await orch.run_search(search)
    release.set()
    assert await asyncio.to_thread(left.wait, 10)
    assert len(boards.calls) == 1, "no further query"
    assert test_db.query(Job).count() == 0


def test_a_run_that_committed_cannot_be_given_up():
    control = run_control.RunControl()
    with control.committing({"new_jobs": 3}):
        pass
    assert control.abandon() == {"new_jobs": 3}
    control.check()
    other = run_control.RunControl()
    assert other.abandon() is None
    with pytest.raises(run_control.RunAbandoned):
        with other.committing({}):
            pytest.fail("committed")


def test_asking_ends_before_the_time_does(test_db, boards):
    _overlapping(boards)
    plan_search = _search(test_db)
    from backend.scraper.query_plan import expand
    boards.before = lambda kw: time.sleep(0.05)
    answers = js.fetch_answers(js.plan_requests(plan_search, expand(plan_search)), None, run_control.RunControl(0.05))
    assert len(boards.calls) == 1
    assert answers[1].boards["indeed"] == {"status": "skipped", "fetched": 0, "error": "the run's time was nearly over"}


@pytest.mark.asyncio
async def test_run_all_leaves_out_a_search_that_is_running_on_its_own(test_db, boards):
    busy, other = _search(test_db, None, "Busy", search_term="busy"), _search(test_db, None, "Other", search_term="other")
    with run_control.running(busy.id):
        outcome = await orch.run_all(force=True)
        with pytest.raises(run_control.SearchAlreadyRunning):
            await orch.run_search(busy)
    assert [t for t, _, _ in boards.asked] == ["other"]
    assert outcome["already_running"] == ["Busy"] and other.id
    assert "already_running" not in await orch.run_all(force=True)


@pytest.mark.asyncio
async def test_stopping_one_search_of_a_run_all_lets_the_next_one_run(test_db, boards):
    first, last = _search(test_db, "ab", "First", priority=1), _search(test_db, "xy", "Last", priority=2)
    boards.before = lambda kw: kw["search_term"] == "a" and run_control.active(first.id).stop()
    await orch.run_all(force=True)
    assert [t for t, _, _ in boards.asked] == ["a", "x", "y"]
    assert _log(test_db, first) and _log(test_db, last)


@pytest.mark.asyncio
async def test_a_group_waits_for_its_own_interval(test_db, boards):
    recent = datetime.now(timezone.utc) - timedelta(minutes=10)
    _search(test_db, "ab", "Later", run_interval_minutes=600, last_run_at=recent)
    _search(test_db, "xy", "Paused").active = False
    test_db.commit()
    await orch.run_all()
    assert boards.calls == []


@pytest.mark.asyncio
async def test_stopping_a_source_that_does_not_stop_itself_cancels_it(test_db, monkeypatch):
    from backend.scraper.sources import levelsfyi
    started = asyncio.Event()

    async def _hangs(search, shared=None):
        started.set()
        await asyncio.Event().wait()
    monkeypatch.setattr(levelsfyi, "run", _hangs)
    s = Search(name="L", search_mode="levels_fyi", direct_url="https://www.levels.fyi/jobs")
    test_db.add(s)
    test_db.commit()
    task = asyncio.create_task(orch.run_search(s))
    await started.wait()
    run_control.active(s.id).stop()
    result = await asyncio.wait_for(task, 5)
    assert result["stopped"] and result["new_jobs"] == 0 and result["error"] is None


@pytest.mark.asyncio
async def test_a_source_of_one_site_is_left_alone_as_a_whole(test_db, monkeypatch):
    from backend.scraper.sources import trulyremote
    monkeypatch.setattr(trulyremote, "run", lambda *a, **kw: pytest.fail("asked"))
    cooldown.refused("trulyremote", 429, "3600")
    out = await orch.run_search(Search(name="T", search_mode="trulyremote"))
    assert out["error"].startswith("TrulyRemoteWork.com was not asked: waiting until")
    assert orch.cooldown_sources(Search(search_mode="trulyremote", sources=[])) == ["trulyremote"]
    assert orch.cooldown_sources(Search(search_mode="apify", sources=["linkedin"])) == ["apify"]


# ── what leaves the account's own rows ───────────────────────────────────────

@pytest.mark.asyncio
async def test_no_log_line_summary_or_telemetry_event_names_a_term(test_db, boards, caplog):
    from backend.models.db import ActivityLog
    from backend.telemetry import events
    boards.rows = {"zebra one": [_row("indeed", 1)]}
    boards.errors = {"zebra two": {"linkedin": LIMITED}}
    search = _search(test_db, ("zebra one", "zebra two"))
    with caplog.at_level(logging.DEBUG, logger="jobnavigator"):
        result = await _run(search)
    log = _log(test_db, search)
    out = "\n".join([caplog.text, orch.summarize_search_run("Group", result), json.dumps(log.source_breakdown),
                     *(a.message for a in test_db.query(ActivityLog).all()),
                     json.dumps(events.scraper_health(test_db, datetime.now(timezone.utc) - timedelta(hours=1), "full"))])
    assert "zebra" not in out
    assert "jobspy:indeed" in out


# ── every term gets its turn ─────────────────────────────────────────────────

def _waits_are_over(db):
    db.expire_all()
    for row in db.query(SourceCooldown).all():
        row.until = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()


@pytest.mark.asyncio
async def test_later_terms_get_their_turn_on_a_board_that_refuses(test_db, boards, monkeypatch):
    """LinkedIn refuses every third request: over the runs it answers every term, and the board
    that never refuses is asked every term in each run, in the same requests."""
    import jobspy
    count, answered = {"linkedin": 0}, set()

    def scrape(**kw):
        boards.errors = {}
        if "linkedin" in kw["site_name"]:
            count["linkedin"] += 1
            if count["linkedin"] % 3 == 0:
                boards.errors = {kw["search_term"]: {"linkedin": LIMITED}}
            else:
                answered.add(kw["search_term"])
        return boards(**kw)
    monkeypatch.setattr(jobspy, "scrape_jobs", scrape)
    search = _search(test_db, tuple("abcdefgh"))
    for _ in range(5):
        boards.calls.clear()
        await _run(search)
        assert sorted(c["search_term"] for c in boards.calls if "indeed" in c["site_name"]) == list("abcdefgh")
        assert len(boards.calls) == 8
        _waits_are_over(test_db)
    assert answered == set("abcdefgh")
    log = _log(test_db, search)
    assert log.query_breakdown["totals"]["queries"] == 8 and len(log.query_breakdown["queries"]) == 16


def _simulate(terms, refuses_at, runs, asleep=lambda run, board: False, poison=(), types=None, cut=None):
    """Runs of one search against boards that refuse their n-th request of a run (`refuses_at`),
    through the breakdown each run stores: {board: the queries it answered}."""
    from types import SimpleNamespace
    from backend.scraper import query_plan
    search = SimpleNamespace(search_mode="keyword", sources=list(refuses_at), search_term=None, job_type="fulltime",
                             search_terms=[{"term": t, "enabled": True} for t in terms], job_types=types)
    plan, last = query_plan.expand(search), []
    answered = {b: set() for b in refuses_at}
    for run in range(runs):
        entries, asked, out = [], dict.fromkeys(refuses_at, 0), {b for b in refuses_at if asleep(run, b)}
        queries = query_plan.in_turn(plan, last)
        assert sorted((q.term, q.job_type, b) for q in queries for b in q.sources) == sorted(
            (q.term, q.job_type, b) for q in plan.queries for b in q.sources)
        for i, q in enumerate(queries):
            for b in q.sources:
                status = "skipped" if cut and i >= cut else "cooldown" if b in out else "ok"
                if status == "ok":
                    asked[b] += 1
                    if asked[b] == refuses_at[b] or (b, q.term) in poison:
                        status = "failed"
                        out.add(b)
                    else:
                        answered[b].add((q.term, q.type_on(b)))
                entries.append({"term": q.term, "job_type": q.type_on(b), "source": b, "status": status})
        last = entries
    return answered


@pytest.mark.parametrize("terms", range(2, 10))
@pytest.mark.parametrize("nth", [2, 3, 4])
def test_no_term_starves_whatever_the_numbers(terms, nth):
    names = "abcdefghi"[:terms]
    everything = {(t, None) for t in names}
    assert _simulate(names, {"linkedin": nth}, 2 * terms)["linkedin"] == everything
    # Two boards that refuse at different places are each owed other terms.
    both = _simulate(names, {"linkedin": nth, "indeed": nth + 3}, 2 * terms)
    assert both["linkedin"] == everything and both["indeed"] == {(t, "fulltime") for t in names}


def test_a_waiting_board_does_not_keep_another_from_its_turns():
    """LinkedIn is asked in every fifth run only; Indeed refuses its fourth request in each."""
    found = _simulate("abcdefgh", {"linkedin": 3, "indeed": 4}, 40, asleep=lambda run, b: b == "linkedin" and run % 5)
    assert found == {"linkedin": {(t, None) for t in "abcdefgh"}, "indeed": {(t, "fulltime") for t in "abcdefgh"}}


def test_a_term_a_board_always_refuses_does_not_hold_up_the_others():
    found = _simulate("abcdef", {"linkedin": 99}, 12, poison={("linkedin", "a"), ("linkedin", "b")})
    assert found["linkedin"] == {(t, None) for t in "cdef"}


def test_a_run_cut_short_goes_on_where_it_stopped_with_several_types():
    boards = {"indeed": 99, "naukri": 99, "linkedin": 3}
    found = _simulate("abcd", boards, 12, types=["fulltime", "contract", "internship"], cut=5)
    assert found["indeed"] == {(t, k) for t in "abcd" for k in ("fulltime", "contract", "internship")}
    assert found["naukri"] == {(t, k) for t in "abcd" for k in (None, "internship")}
    assert found["linkedin"] == {(t, None) for t in "abcd"}


def test_without_a_claim_the_order_and_the_requests_stay_as_planned():
    from types import SimpleNamespace
    from backend.scraper import query_plan
    plan = query_plan.expand(SimpleNamespace(
        search_mode="keyword", sources=["indeed", "linkedin"], search_term=None, job_type=None,
        search_terms=[{"term": t, "enabled": True} for t in "ab"], job_types=["fulltime", "contract"]))
    ran = [{"term": q.term, "job_type": q.type_on(b), "source": b, "status": "empty"}
           for q in plan.queries for b in q.sources]
    assert query_plan.in_turn(plan, []) == plan.queries == query_plan.in_turn(plan, ran)


# ── refusals ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_board_that_served_first_is_not_refused_in_a_row(test_db, boards):
    search = _search(test_db, None, search_term="x", sources=["linkedin"])
    for i in range(3):
        boards.rows = {"x": [_row("linkedin", i, title=f"Eng {i}")]}
        boards.errors = {"x": {"linkedin": LIMITED}}
        assert (await _run(search))["new_jobs"] == 1
        assert cooldown.cooling(["linkedin"])["linkedin"]["hits"] == 1
        _waits_are_over(test_db)
    boards.rows = {}
    await _run(search)
    assert cooldown.cooling(["linkedin"])["linkedin"]["hits"] == 2      # it gave nothing: twice in a row


@pytest.mark.parametrize("fields", [
    {"search_mode": "keyword", "sources": ["linkedin"]}, {"search_mode": "keyword", "sources": ["linkedin"], "terms": "ab"},
    {"search_mode": "himalayas", "sources": []}, {"search_mode": "creative", "sources": ["behance"]}])
@pytest.mark.asyncio
async def test_a_run_that_asked_nobody_stays_due(test_db, boards, monkeypatch, fields):
    from backend.scraper._shared import job_boards
    asked = []

    async def listing(client, search, limit):
        asked.append(1)
        return []
    for module in ("himalayas", "creative"):
        source = __import__(f"backend.scraper.sources.{module}", fromlist=["BOARDS"])
        monkeypatch.setattr(source, "BOARDS", {k: job_boards.Board(k, listing) for k in source.BOARDS})
    terms = [{"term": t, "enabled": True} for t in fields.pop("terms", "")] or None
    search = Search(name="Daily", active=True, search_term="x", search_terms=terms, run_interval_minutes=1440,
                    hours_old=24, **fields)
    test_db.add(search)
    test_db.commit()
    board, = orch.cooldown_sources(search)
    cooldown.refused(board, 429)
    await orch.run_all()
    test_db.expire_all()
    assert not boards.calls and not asked and search.last_run_at is None
    assert test_db.query(ScrapeLog).count() == 1      # the history says why nothing was asked
    _waits_are_over(test_db)
    await orch.run_all()
    assert len(boards.calls) + len(asked) == (2 if terms else 1)
    test_db.expire_all()
    assert search.last_run_at is not None


# ── the user's limit ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("fields", [
    {"search_terms": [{"term": "a", "enabled": True}], "job_types": ["fulltime", "contract"]},
    {"search_terms": [{"term": "a", "enabled": True}, {"term": "b", "enabled": False}]}, {}])
@pytest.mark.asyncio
async def test_the_users_limit_binds_a_search_of_one_query_and_says_so(test_db, boards, fields):
    boards.rows = {"a": [_row("linkedin", i, title=f"E{i}") for i in range(20)]}
    search = _search(test_db, None, search_term="a", group_budget=2, sources=["linkedin"], **fields)
    tested = await js.preview(search, test_db)
    assert tested["query_breakdown"]["totals"]["over_budget"] == 18
    result = await _run(search)
    assert result["new_jobs"] == 2
    log = _log(test_db, search)
    assert log.query_breakdown["totals"]["over_budget"] == 18
    assert "18 new postings were left for the next run: the limit is 2 new jobs a run" in log.query_breakdown["notes"]
    assert "(1 term, 1 query, 18 over the limit)" in orch.summarize_search_run("Group", result)
    boards.rows = {"a": boards.rows["a"][:3]}
    assert (await _run(search))["new_jobs"] == 1 and _log(test_db, search).query_breakdown is None


@pytest.mark.asyncio
async def test_a_posting_returned_twice_was_not_filtered(test_db, boards):
    rows = [_row("linkedin", i, title=f"E{i}") for i in range(5)]
    boards.rows = {"a": rows + rows[:4]}
    search = _search(test_db, None, search_term="a", group_budget=2, sources=["linkedin"])
    tested = (await js.preview(search, test_db))["query_breakdown"]["totals"]
    await _run(search)
    stored = _log(test_db, search).query_breakdown["totals"]
    for totals in (tested, stored):
        assert {k: totals[k] for k in ("fetched", "unique", "new", "over_budget", "duplicate", "known", "filtered")} == {
            "fetched": 9, "unique": 5, "new": 2, "over_budget": 3, "duplicate": 4, "known": 0, "filtered": 0}


# ── stop ─────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_stop_while_job_pages_are_read_is_recorded(test_db, boards, monkeypatch):
    import backend.scraper._shared.employer_text as employer_text
    search = _search(test_db, None, name="x", search_term="x")

    async def slow(todo, *a, **k):
        run_control.active(search.id).stop()
        await asyncio.sleep(30)
    monkeypatch.setattr(employer_text, "missing_descriptions", slow)
    boards.rows = {"x": [_row("linkedin", 1, description=None)]}
    result = await _run(search)
    assert result["stopped"] and result["new_jobs"] == 1
    log = _log(test_db, search)
    assert log.query_breakdown["stopped"] and not log.is_warning
    assert "stopped" in orch.summarize_search_run("x", result)


def test_a_stop_waits_for_the_run_it_names(test_db, monkeypatch):
    """Run all reaches a search before its own queued run, which the user has stopped."""
    import backend.job_monitor as jm
    run_control.stop_when_started("X", "queued")
    monkeypatch.setattr(jm, "current_run_id", lambda: "run-all")
    with run_control.running("X") as control:
        assert not control.stopped
    monkeypatch.setattr(jm, "current_run_id", lambda: "queued")
    with run_control.running("X") as control:
        assert control.stopped
    with run_control.running("X") as control:
        assert not control.stopped


# ── jobs that were dropped, stored before, or found by a search that is gone ──

@pytest.mark.parametrize("way", ["bulk", "patch"])
@pytest.mark.asyncio
async def test_a_job_the_user_ignored_stays_ignored(test_db, boards, way):
    from fastapi import BackgroundTasks
    from backend.api.routes_jobs import bulk_update_jobs, update_job
    boards.rows = {"x": [_row("indeed", 1), _row("indeed", 2, title="Systems Engineer")]}
    strict = _search(test_db, None, "A", search_term="x", title_include_keywords=["Nurse"], sources=["indeed"])
    other = _search(test_db, None, "B", search_term="x", sources=["indeed"])
    await _run(strict)
    job = test_db.query(Job).filter(Job.title == "Network Engineer").one()
    for status in ("saved", "ignored"):
        if way == "bulk":
            bulk_update_jobs({"job_ids": [str(job.id)], "updates": {"status": status}}, db=test_db)
        else:
            await update_job(str(job.id), {"status": status}, BackgroundTasks(), db=test_db)
    assert (await _run(other))["new_jobs"] == 1       # the one only a filter dropped
    test_db.expire_all()
    assert {j.title: j.status for j in test_db.query(Job).all()} == {"Network Engineer": "ignored",
                                                                     "Systems Engineer": "new"}


@pytest.mark.parametrize("way", ["bulk", "patch"])
@pytest.mark.asyncio
async def test_an_undo_gives_a_filtered_job_back_to_the_filters(test_db, boards, way):
    """It is not the user's own "ignored": another search may still bring the job to the feed."""
    from fastapi import BackgroundTasks
    from backend.api.routes_jobs import bulk_update_jobs, update_job
    boards.rows = {"x": [_row("indeed", 1)]}
    strict = _search(test_db, None, "A", search_term="x", title_include_keywords=["Nurse"], sources=["indeed"])
    other = _search(test_db, None, "B", search_term="x", sources=["indeed"])
    await _run(strict)
    job = test_db.query(Job).one()
    sid = str(job.id)

    async def change(updates):
        if way == "bulk":
            return bulk_update_jobs({"job_ids": [sid], "updates": updates}, db=test_db)["previous"][sid]
        return (await update_job(sid, updates, BackgroundTasks(), db=test_db))["previous"]
    was = await change({"status": "skip"})
    assert was == {"status": "ignored", "ignored_reason": "filter"} and job.ignored_reason is None
    assert await change(was) == {"status": "skip"}
    assert (await _run(other))["new_jobs"] == 1
    test_db.expire_all()
    assert (job.status, job.ignored_reason) == ("new", None)
    await change({"status": "saved", "ignored_reason": "filter"})      # it belongs to `ignored` alone
    assert (job.status, job.ignored_reason) == ("saved", None)


@pytest.mark.asyncio
async def test_a_company_page_returns_a_job_whose_search_was_deleted(test_db, boards):
    from backend.api.routes_searches import delete_search
    from backend.scraper._shared.sightings import Seen, note_sightings
    boards.rows = {"x": [_row("indeed", 1)]}
    strict = _search(test_db, None, "A", search_term="x", title_include_keywords=["Nurse"], sources=["indeed"])
    await _run(strict)
    delete_search(str(strict.id), db=test_db)
    job = test_db.query(Job).one()
    assert job.search_id is None
    assert note_sightings(test_db, [Seen(job.external_id, "direct", url=job.url)])["promoted"] == 1
    # one the company page dropped itself stays out
    own = Job(external_id="own", company="Acme", title="Nurse", url="https://acme.test/2", source="direct",
              status="ignored", ignored_reason="filter")
    test_db.add(own)
    test_db.commit()
    assert note_sightings(test_db, [Seen("own", "direct", url=own.url)])["promoted"] == 0


@pytest.mark.asyncio
async def test_an_upgraded_job_lists_its_search_once(test_db, boards):
    from backend.api.routes_jobs import _matched_by
    from backend.seed import migrate_job_sightings
    boards.rows = {"Net  Eng": [_row("indeed", 1)]}
    search = _search(test_db, None, search_term="Net  Eng", sources=["indeed"])
    await _run(search)
    page = Job(external_id="p", company="Acme", title="T", url="https://f.test/1", source="freehire", search_id=search.id)
    test_db.add(page)
    test_db.query(JobSighting).delete()       # as stored by the release before sightings
    test_db.commit()
    assert migrate_job_sightings(test_db) == 2
    await _run(search)
    test_db.expire_all()
    job = test_db.query(Job).filter(Job.source == "jobspy_indeed").one()
    match, = _matched_by(test_db, [job.id])[job.id]
    assert match["query"] == "Net  Eng" and match["times_seen"] == 2
    assert test_db.query(JobSighting).filter(JobSighting.job_id == page.id).one().query is None


# ── the library's own log ────────────────────────────────────────────────────

@pytest.mark.parametrize("board", ["linkedin", "google", "bayt", "naukri", "indeed"])
def test_a_failed_connection_logs_no_term(test_db, caplog, board):
    caplog.set_level(logging.INFO)
    search = Search(name="N", search_mode="keyword", search_term="secretterm", location="Austin", sources=[board])
    js._ask(js.jobspy_kwargs(search, "http://127.0.0.1:9"), {})     # a closed local port: no network
    assert f"jobspy.{board}" in {r.name for r in caplog.records if r.levelno >= logging.ERROR}
    assert "secretterm" not in caplog.text and "Austin" not in caplog.text


@pytest.mark.parametrize("said,logged", [
    ("Max retries exceeded with url: /jobs?q=secret (Caused by X)", "Max retries exceeded with url: (left out) (Caused by X)"),
    ("404 Client Error for url: https://b.test/en/jobs/secret-jobs/", "404 Client Error for url: (left out)"),
    ('Get "https://b.test/s?q=secret": timeout', 'Get "https://b.test/s": timeout'),
    ("location 'Secret, TX' not found", "location not found"), ("search page: 2", "search page: 2")])
def test_what_the_library_says_is_kept_without_the_search(caplog, said, logged):
    with caplog.at_level(logging.INFO):
        logging.getLogger("jobspy.glassdoor").error(said)
    assert [r.getMessage() for r in caplog.records] == [logged]
