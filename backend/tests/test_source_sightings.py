"""Every source reports the postings it saw, new and known alike (scraper/_shared/sightings.py),
with the facts it reads, and finding a job again changes nothing the user did to it."""

import pytest

import backend.scraper._shared.analysis as analysis
import backend.scraper._shared.job_boards as job_boards
import backend.scraper.sources.apify as apify
import backend.scraper.sources.caribbeanjobs as caribbeanjobs
import backend.scraper.sources.company_pages as company_pages
import backend.scraper.sources.freehire as freehire
import backend.scraper.sources.jobright as jobright
import backend.scraper.sources.levelsfyi as levelsfyi
import backend.scraper.sources.linkedin_extension as linkedin_extension
import backend.scraper.sources.linkedin_personal as linkedin_personal
import backend.scraper.sources.trulyremote as trulyremote
from backend.accounts.context import use_account
from backend.models.db import Account, Application, Company, Job, JobSighting, Resume, Search, Setting

TEXT = "You run the network of a hospital group and keep forty sites online. " * 3


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    async def no_h1b(job, db=None, company_lookup=None, phrases=None):
        job.h1b_jd_flag = "no sponsorship" in (job.description or "")

    async def instant(*_a, **_k):
        return None

    async def no_links(_urls, *_a, **_k):
        return {}

    async def no_text(*_a, **_k):
        return 0
    monkeypatch.setattr("backend.analyzer.h1b_checker.check_job_h1b", no_h1b)
    monkeypatch.setattr(analysis, "check_job_h1b", no_h1b)
    monkeypatch.setattr(linkedin_extension, "check_job_h1b", no_h1b)
    monkeypatch.setattr("backend.scraper._shared.employer_text.employer_descriptions", no_text)
    for mod in (job_boards, jobright, levelsfyi, linkedin_personal):
        monkeypatch.setattr(mod, "resolve_short_links", no_links)
    for mod in (jobright, linkedin_personal, linkedin_extension):
        monkeypatch.setattr(mod.asyncio, "sleep", instant)


class _Closable:
    async def close(self, *_a, **_k):
        return None
    stop = goto = add_cookies = close


async def _nothing(*_a, **_k):
    return None


def _const(value):
    async def give(*_a, **_k):
        return value() if callable(value) else value
    return give


# One stub per source: `n` postings "Network Engineer 0..n-1", each stating what the source states.

def _freehire(mp, n):
    mp.setattr(freehire, "_fetch_all", _const([
        {"title": f"Network Engineer {i}", "company": "Acme", "url": f"https://acme.test/jobs/{i}",
         "description": TEXT, "location": "Berlin, Germany", "posted_at": "2027-01-02T10:00:00Z", "public_slug": f"s{i}",
         "enrichment": {"employment_type": "contract", "salary_min": 60000, "salary_max": 80000,
                        "salary_currency": "EUR", "salary_period": "year"}} for i in range(n)]))
    return freehire.run


def _jobright(mp, n):
    pages = {0: [{"jobResult": {"jobId": f"jr{i}", "jobTitle": f"Network Engineer {i}", "applyLink": f"https://acme.test/jobs/{i}",
                                "jobSummary": TEXT, "salaryDesc": "$45/hr - $60/hr", "publishTimeDesc": "3 days ago"},
                  "companyResult": {"companyName": "Acme"}} for i in range(n)]}

    async def page(_sid, position, *_a, **_k):
        return pages.get(position, [])
    mp.setattr(jobright, "_ensure_session", _const("session"))
    mp.setattr(jobright, "_fetch_recommendations", page)
    return jobright.run


def _levels(mp, n):
    mp.setattr(levelsfyi, "_get_browser", _const((_Closable(), _Closable())))
    mp.setattr(levelsfyi, "_scrape_levelsfyi", _const(lambda: [
        {"title": f"Network Engineer {i}", "company": "Acme", "url": f"https://www.levels.fyi/jobs?jobId=abc{i}",
         "application_url": f"https://acme.test/jobs/{i}", "description": TEXT + "Pay: $1 - $2.", "location": "Austin, TX",
         "salary_min": 150000, "salary_max": 190000, "date_posted": "2 days ago"} for i in range(n)]))
    return levelsfyi.run


def _personal(mp, n):
    mp.setattr(linkedin_personal, "_check_set_up", lambda *_a: None)
    mp.setattr(linkedin_personal, "_get_linkedin_browser", _const((_Closable(),) * 4))
    for name in ("_ensure_logged_in", "_enrich_apply_urls", "_save_cookies"):
        mp.setattr(linkedin_personal, name, _nothing)
    mp.setattr(linkedin_personal, "_scrape_collection", _const(lambda: [
        {"title": f"Network Engineer {i}", "company": "Acme", "url": f"https://www.linkedin.com/jobs/view/70000{i}/",
         "linkedin_url": f"https://www.linkedin.com/jobs/view/70000{i}/", "job_id": f"70000{i}",
         "description": TEXT, "salary_text": "$45/hr - $60/hr"} for i in range(n)]))
    return linkedin_personal.run


def _apify(mp, n):
    mp.setattr(apify, "_token", lambda: "key")
    mp.setattr(apify, "_run_actor", _const([
        {"id": str(80000 + i), "title": f"Network Engineer {i}", "companyName": "Acme", "description": TEXT,
         "salary": "$45.00/hr - $60.00/hr", "postedDate": "2027-01-02", "contractType": "Full-time"} for i in range(n)]))
    return apify.run


def _caribbean(mp, n):
    rows = [{"title": f"Network Engineer {i}", "company": "Acme", "url": f"https://www.caribbeanjobs.com/job-{i}.aspx",
             "location": "Port of Spain", "description": "", "salary_min": 8000, "salary_max": 10000,
             "salary_currency": "TTD", "salary_unit": "MONTH", "posted": "2027-01-05"} for i in range(n)]
    mp.setattr(caribbeanjobs, "_fetch_listings_for", _const(lambda: [dict(r) for r in rows]))
    mp.setattr(caribbeanjobs, "_fetch_details", _const({r["url"]: {
        "description": TEXT, "date_posted": "2027-01-02", "closes": "2099-02-01T00:00:00Z", "employment_type": "FULL_TIME"}
        for r in rows}))
    return caribbeanjobs.run


def _trulyremote(mp, n):
    rows = [{"title": f"Network Engineer {i}", "company": "Acme", "url": f"https://trulyremote.co/jobs/{i}", "location": "Worldwide",
             "description": "", "employment_type": "Full-Time", "posted": "2027-01-02",
             **trulyremote._salary_fields("£60,000 - £70,000 a year")} for i in range(n)]
    mp.setattr(trulyremote, "_fetch_roster", _const(rows))
    mp.setattr(trulyremote, "_fetch_details", _const({r["url"]: {"description": TEXT} for r in rows}))
    return trulyremote.run


def _board(mp, n):
    async def listing(_client, _search, _limit):
        return [job_boards.make_row(
            title=f"Network Engineer {i}", company="Acme", url=f"https://board.test/{i}", description=TEXT, ref=f"r{i}",
            posted="2027-01-02T00:00:00+00:00",
            facts={**job_boards.pay_facts(45, 60, "HOURLY", "USD"), "employment_type": "CONTRACTOR", "closes_at": "2099-02-01"})
            for i in range(n)]

    async def run(search):
        return await job_boards.run(search, {"himalayas": job_boards.Board("Himalayas", listing)})
    return run


def _company_page(mp, n):
    mp.setattr(company_pages, "_fetch_postings", _const(lambda: ([
        {"title": f"Network Engineer {i}", "url": f"https://acme.wd1.myworkdayjobs.com/x/job/Austin/Network-Engineer_R-9000{i}"}
        for i in range(n)], [])))
    mp.setattr(company_pages, "_fetch_descriptions_parallel", _const(lambda: []))
    return None


# (stub, search fields, jobs.source, the pay the source states)
SOURCES = {
    "freehire": (_freehire, dict(search_mode="freehire", search_term="x"), (60000, 80000, "EUR", "year")),
    "jobright": (_jobright, dict(search_mode="jobright"), (45, 60, "USD", "hour")),
    "levels_fyi": (_levels, dict(search_mode="levels_fyi", direct_url="https://www.levels.fyi/jobs?x=1"), (150000, 190000, "USD", "year")),
    "linkedin_personal": (_personal, dict(search_mode="linkedin_personal", sources=["recommended"]), (45, 60, "USD", "hour")),
    "apify_linkedin": (_apify, dict(search_mode="apify", search_term="x", sources=["apify_linkedin"]), (45, 60, "USD", "hour")),
    "caribbeanjobs": (_caribbean, dict(search_mode="caribbeanjobs", search_term="x"), (8000, 10000, "TTD", "month")),
    "trulyremote": (_trulyremote, dict(search_mode="trulyremote"), (60000, 70000, "GBP", "year")),
    "himalayas": (_board, dict(search_mode="himalayas", search_term="x"), (45, 60, "USD", "hour")),
}


def _search(db, name, **kw):
    s = Search(name=name, title_include_keywords=[], title_exclude_keywords=kw.pop("exclude", []), **kw)
    db.add(s)
    db.commit()
    return s


def _pay(job):
    return job.pay_min, job.pay_max, job.pay_currency, job.pay_period


@pytest.mark.parametrize("source", SOURCES)
@pytest.mark.asyncio
async def test_new_and_known_postings_are_sighted_and_nothing_of_the_users_changes(source, monkeypatch, test_db):
    stub, fields, pay = SOURCES[source]
    run = stub(monkeypatch, 2)
    a, b = _search(test_db, "A", **fields), _search(test_db, "B", **fields)
    out = await run(a)
    assert out["error"] is None and out["new_jobs"] == 2
    test_db.expire_all()
    jobs = test_db.query(Job).order_by(Job.title).all()
    assert [j.source for j in jobs] == [source] * 2
    assert _pay(jobs[0]) == pay and jobs[0].salary_source != "lca_estimate"
    assert {(s.search_id, s.source, s.times_seen) for s in test_db.query(JobSighting)} == {(a.id, source, 1)}

    j = jobs[0]
    j.status, j.saved, j.seen, j.cv_scores, j.best_cv_score = "applied", True, True, {"k": 88}, 88
    jobs[1].status = "skip"
    test_db.add_all([Application(job_id=j.id, notes="mine"), Resume(name="Tailored copy", is_base=False, job_id=j.id, json_data={})])
    test_db.commit()
    kept = {x.id: (x.status, x.saved, x.seen, x.cv_scores, x.best_cv_score, x.search_id, x.discovered_at, x.title, x.url,
                   x.description, _pay(x)) for x in jobs}

    assert (await run(b))["new_jobs"] == 0
    assert (await run(a))["new_jobs"] == 0
    test_db.expire_all()
    again = test_db.query(Job).all()
    assert {x.id: (x.status, x.saved, x.seen, x.cv_scores, x.best_cv_score, x.search_id, x.discovered_at, x.title, x.url,
                   x.description, _pay(x)) for x in again} == kept
    assert test_db.query(Application).one().notes == "mine" and test_db.query(Resume).count() == 1
    rows = {(s.job_id, s.search_id): s.times_seen for s in test_db.query(JobSighting)}
    assert rows == {(x.id, sid): n for x in again for sid, n in ((a.id, 2), (b.id, 1))}


@pytest.mark.parametrize("source,facts", [
    ("freehire", ("contract", "2027-01-02", None)), ("apify_linkedin", ("fulltime", "2027-01-02", None)),
    ("caribbeanjobs", ("fulltime", "2027-01-02", "2099-02-01")), ("trulyremote", ("fulltime", "2027-01-02", None)),
    ("himalayas", ("contract", "2027-01-02", "2099-02-01"))])
@pytest.mark.asyncio
async def test_the_dates_and_employment_type_a_source_states_are_kept(source, facts, monkeypatch, test_db):
    stub, fields, _pay_ = SOURCES[source]
    await stub(monkeypatch, 1)(_search(test_db, "A", **fields))
    j = test_db.query(Job).one()
    day = lambda d: d.date().isoformat() if d else None  # noqa: E731
    assert (j.employment_type, day(j.posted_at), day(j.closes_at)) == facts


@pytest.mark.asyncio
async def test_an_age_is_read_as_a_date(monkeypatch, test_db):
    await _jobright(monkeypatch, 1)(_search(test_db, "A", search_mode="jobright"))
    posted = test_db.query(Job).one().posted_at
    from datetime import datetime, timezone
    assert 2.9 < (datetime.now(timezone.utc) - posted.replace(tzinfo=timezone.utc)).total_seconds() / 86400 < 3.1


@pytest.mark.asyncio
async def test_foreign_pay_is_not_stored_as_us_dollars(monkeypatch, test_db):
    await _freehire(monkeypatch, 1)(_search(test_db, "A", search_mode="freehire", search_term="x"))
    j = test_db.query(Job).one()
    assert (j.salary_min, j.salary_max) == (None, None) and j.pay_currency == "EUR"


@pytest.mark.asyncio
async def test_levels_pay_is_not_replaced_by_the_text_or_an_estimate(monkeypatch, test_db):
    await _levels(monkeypatch, 1)(_search(test_db, "A", **SOURCES["levels_fyi"][1]))
    j = test_db.query(Job).one()
    assert (j.salary_min, j.salary_max, j.salary_source) == (150000, 190000, "levels_fyi")


@pytest.mark.asyncio
async def test_a_board_row_dropped_after_its_page_returns_for_a_search_that_keeps_it(monkeypatch, test_db):
    """The caribbeanjobs page renames the job, search A drops it; search B wants it."""
    run = _caribbean(monkeypatch, 1)
    renamed = _const({"https://www.caribbeanjobs.com/job-0.aspx": {"title": "Intern Network Engineer", "description": TEXT}})
    monkeypatch.setattr(caribbeanjobs, "_fetch_details", renamed)
    fields = SOURCES["caribbeanjobs"][1]
    a = _search(test_db, "A", exclude=["intern"], **fields)
    assert (await run(a))["new_jobs"] == 0
    j = test_db.query(Job).one()
    assert (j.status, j.ignored_reason) == ("ignored", "filter")
    assert (await run(a))["new_jobs"] == 0, "its own filter still drops it"
    b = _search(test_db, "B", **fields)
    out = await run(b)
    test_db.expire_all()
    j = test_db.query(Job).one()
    assert out["new_jobs"] == 1 and (j.status, j.ignored_reason, j.search_id) == ("new", None, b.id)


@pytest.mark.asyncio
async def test_a_body_excluded_row_says_so_and_stays_out(monkeypatch, test_db):
    run = _board(monkeypatch, 1)

    async def flagged(job, db=None, **_k):
        job.h1b_jd_flag = True
    monkeypatch.setattr(analysis, "check_job_h1b", flagged)
    fields = SOURCES["himalayas"][1]
    await run(_search(test_db, "A", **fields))
    await run(_search(test_db, "B", **fields))
    j = test_db.query(Job).one()
    assert (j.status, j.ignored_reason) == ("ignored", "body")


@pytest.mark.asyncio
async def test_company_pages_sight_without_a_search(monkeypatch, test_db):
    _company_page(monkeypatch, 3)
    monkeypatch.setattr(company_pages, "_needs_browser", lambda urls: False)
    co = Company(name="Acme", active=True, scrape_urls=["https://acme.wd1.myworkdayjobs.com/x"], title_exclude_keywords=["2"])
    test_db.add(co)
    test_db.commit()
    assert (await company_pages.scrape_single_career_page(co))["new_jobs"] == 2
    j = test_db.query(Job).filter(Job.title == "Network Engineer 0").one()
    assert j.requisition_id == "R-90000"
    dropped = test_db.query(Job).filter(Job.title == "Network Engineer 2").one()
    assert (dropped.status, dropped.ignored_reason) == ("ignored", "filter")
    j.status = "saved"
    test_db.commit()
    assert (await company_pages.scrape_single_career_page(co))["new_jobs"] == 0
    test_db.expire_all()
    rows = test_db.query(JobSighting).all()
    assert len(rows) == 2 and {(s.search_id, s.source, s.times_seen) for s in rows} == {(None, "direct", 2)}
    assert test_db.query(Job).filter(Job.status == "saved").count() == 1


@pytest.mark.asyncio
async def test_the_linkedin_import_sights_new_and_known_jobs(monkeypatch, test_db):
    async def voyager(_page, lid):
        return {"title": f"Network Engineer {lid}", "company": "Acme", "description": TEXT, "location": "Austin, TX"}
    monkeypatch.setattr(linkedin_extension, "_load_session_cookies", lambda: [{"name": "x"}])
    monkeypatch.setattr(linkedin_personal, "_get_linkedin_browser", _const((_Closable(),) * 4))
    monkeypatch.setattr(linkedin_extension, "_voyager_fetch", voyager)
    s = _search(test_db, "Extension LI", search_mode="linkedin_extension")
    await linkedin_extension.enrich(["900001"])
    test_db.query(Job).update({"status": "applied"})
    test_db.commit()
    await linkedin_extension.enrich(["900001", "900002"])
    test_db.expire_all()
    rows = {j.linkedin_job_id: (j.status, j.sightings[0].search_id, j.sightings[0].times_seen) for j in test_db.query(Job)}
    assert rows == {"900001": ("applied", s.id, 2), "900002": ("new", s.id, 1)}


@pytest.mark.asyncio
async def test_two_accounts_keep_their_own_provenance(monkeypatch, test_db):
    run = _freehire(monkeypatch, 1)
    fields = SOURCES["freehire"][1]
    mine = _search(test_db, "mine", **fields)
    await run(mine)
    member = Account(name="M", role="member")
    test_db.add(member)
    test_db.commit()
    with use_account(member.id):
        theirs = _search(test_db, "theirs", **fields)
        await run(theirs)
        assert [(s.search_id, s.times_seen) for s in test_db.query(JobSighting)] == [(theirs.id, 1)]
        assert test_db.query(Job).count() == 1
    assert [(s.search_id, s.times_seen) for s in test_db.query(JobSighting)] == [(mine.id, 1)]


@pytest.mark.asyncio
async def test_a_failure_to_record_sightings_does_not_lose_the_jobs(monkeypatch, test_db, caplog):
    monkeypatch.setattr("backend.scraper._shared.sightings._note_chunk", lambda *a: 1 / 0)
    out = await _freehire(monkeypatch, 2)(_search(test_db, "A", search_mode="freehire", search_term="secret words"))
    assert out["new_jobs"] == 2 and test_db.query(Job).count() == 2
    assert "ZeroDivisionError" in caplog.text and "secret words" not in caplog.text


def test_a_promoted_job_still_meets_the_accounts_own_exclusions(test_db):
    from backend.scraper._shared.sightings import Seen, note_sightings
    test_db.add_all([Setting(key="body_exclusion_phrases", value='["us citizens only"]'),
                     Setting(key="job_countries_allowed", value='["US"]')])
    a, b = _search(test_db, "A"), _search(test_db, "B")
    for ext, text, place in (("ok", "Fine", "Austin, TX, United States"), ("body", "US citizens only.", "Austin, TX, United States"),
                             ("country", "Fine", "Berlin, Germany")):
        test_db.add(Job(external_id=ext, company="Acme", title=ext, url=f"https://acme.test/{ext}", search_id=a.id,
                        status="ignored", ignored_reason="filter", description=text, location=place))
    test_db.commit()
    out = note_sightings(test_db, [Seen(e, "x") for e in ("ok", "body", "country")], b)
    test_db.commit()
    assert out["promoted"] == 1
    assert {j.external_id: (j.status, j.ignored_reason) for j in test_db.query(Job)} == {
        "ok": ("new", None), "body": ("ignored", "body"), "country": ("ignored", "country")}
