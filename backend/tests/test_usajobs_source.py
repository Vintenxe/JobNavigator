"""USAJOBS source: request, paging, errors, what one announcement becomes, and whose key is used.

No network: a mocked transport answers with hand-written, synthetic pages. They follow what could be
confirmed about the API; they are not recordings, so they prove our side only."""
import copy
import json
import logging
import pathlib
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from backend.accounts.context import use_account
from backend.models.db import Account, Job, JobSighting, ScrapeLog, Search, Setting, SourceCooldown
from backend.scraper import search_modes as M
from backend.scraper import source_options as O
from backend.scraper._shared import cooldown, job_boards
from backend.scraper._shared.job_boards import BoardError, PartialListing
from backend.scraper._shared.postings import READER_VERSION, is_employer_key, posting_key
from backend.scraper.sources import usajobs
from backend.tests.r4_support import set_setting

PAGE = json.loads((pathlib.Path(__file__).parent / "fixtures" / "usajobs_page.json").read_text(encoding="utf-8"))
SENTINEL = "SENTINEL-KEY-do-not-leak-7f3a"
EMAIL = "sentinel.person@example.test"


def _search(**kw):
    base = dict(name="Federal", search_mode="usajobs", search_term="network", location="", is_remote=None,
                hours_old=24, results_wanted=50, sources=[], company_filter=[], company_exclude=[], source_options=None)
    return Search(**{**base, **kw})


def _item(n, **descriptor):
    d = {"PositionID": f"ZZ-{n}", "PositionTitle": f"Analyst {n}", "OrganizationName": "Bureau of Examples",
         "PositionURI": f"https://www.usajobs.gov/job/{900000 + n}", **descriptor}
    return {"MatchedObjectId": str(900000 + n), "MatchedObjectDescriptor": d}


def _body(items, pages=None):
    area = {} if pages is None else {"UserArea": {"NumberOfPages": str(pages)}}
    return {"SearchResult": {"SearchResultCount": len(items), "SearchResultItems": items, **area}}


class Api:
    """The mocked API: `answers` by page number, or one callable for everything."""

    def __init__(self):
        self.requests, self.answers = [], {}

    def __call__(self, request):
        self.requests.append(request)
        answer = self.answers(request) if callable(self.answers) else self.answers.get(
            int(request.url.params["Page"]), _body([]))
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)


@pytest.fixture
def api(monkeypatch, test_db):
    fake = Api()
    real = usajobs._client

    def client(key, email):
        c = real(key, email)          # its headers and redirect rule are what is under test
        c._transport, c._mounts = httpx.MockTransport(fake), {}
        return c
    monkeypatch.setattr(usajobs, "_client", client)
    fake.pauses = []

    async def sleep(seconds):
        fake.pauses.append(seconds)
    monkeypatch.setattr(usajobs.asyncio, "sleep", sleep)
    for name in ("USAJOBS_API_KEY", "USAJOBS_EMAIL"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(f"{name}_FILE", raising=False)
    return fake


@pytest.fixture
def key(test_db):
    set_setting(test_db, "usajobs_api_key", SENTINEL)
    set_setting(test_db, "usajobs_email", EMAIL)


@pytest.fixture
def quiet(monkeypatch):
    async def fake_analyze(job, db=None, arrangement=None):
        job.work_arrangement = arrangement

    async def nothing(*_a, **_k):
        return {}
    monkeypatch.setattr(job_boards, "analyze_inline", fake_analyze)
    monkeypatch.setattr(job_boards, "prefetch_h1b", nothing)
    monkeypatch.setattr(job_boards, "resolve_short_links", nothing)


async def _list(search, limit=50):
    return await usajobs._list(None, search, limit)


# ── the request ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_asks_the_official_host_with_the_documented_headers(api, key):
    api.answers = {1: PAGE}
    await _list(_search(source_options={"series": ["2210", "1550"], "hiring_paths": ["public", "vet"],
                                        "clearances": ["0", "3"]}))
    (r,) = api.requests
    assert str(r.url).startswith("https://data.usajobs.gov/api/Search?")
    assert (r.headers["Host"], r.headers["User-Agent"], r.headers["Authorization-Key"]) == (
        "data.usajobs.gov", EMAIL, SENTINEL)
    assert dict(r.url.params) == {"ResultsPerPage": "50", "Page": "1", "Keyword": "network",
                                  "JobCategoryCode": "2210;1550", "HiringPath": "public;vet",
                                  "SecurityClearanceRequired": "0;3"}


@pytest.mark.asyncio
async def test_unverified_parameters_are_sent_only_when_set(api, key):
    unverified = {*usajobs._UNVERIFIED.values(), usajobs._UNVERIFIED_LOCATION}
    await _list(_search())
    assert not unverified & set(api.requests[0].url.params)
    await _list(_search(location="Denver, Colorado", source_options={
        "agencies": ["ZZ01"], "pay_min": 90000, "pay_max": 150000, "posted_within_days": 7}))
    sent = api.requests[1].url.params
    assert {k: sent[k] for k in unverified} == {
        "LocationName": "Denver, Colorado", "Organization": "ZZ01", "RemunerationMinimumAmount": "90000",
        "RemunerationMaximumAmount": "150000", "DatePosted": "7"}


# ── paging ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_pages_until_results_wanted_with_a_pause_between(api, key):
    api.answers = {p: _body([_item(p * 1000 + i) for i in range(100)], pages=9) for p in range(1, 10)}
    rows = await _list(_search(), 250)
    assert len(rows) == 250 and [r.url.params["Page"] for r in api.requests] == ["1", "2", "3"]
    assert api.pauses == [usajobs.PAGE_PAUSE_SECONDS] * 2


@pytest.mark.asyncio
async def test_paging_ends_at_the_page_count_a_short_page_or_a_repeated_one(api, key):
    api.answers = {1: _body([_item(i) for i in range(10)], pages=2), 2: _body([_item(50)], pages=2)}
    assert len(await _list(_search(), 200)) == 11 and len(api.requests) == 2
    api.requests.clear()
    api.answers = {1: _body([_item(i) for i in range(3)])}            # no page count: 3 of 100 is the end
    assert len(await _list(_search(), 200)) == 3 and len(api.requests) == 1
    api.requests.clear()
    api.answers = lambda r: _body([_item(i) for i in range(100)])     # `Page` ignored: the same page again
    assert len(await _list(_search(), 500)) == 100 and len(api.requests) == 2


@pytest.mark.asyncio
async def test_page_cap(api, key, monkeypatch):
    monkeypatch.setattr(usajobs, "MAX_PAGES", 3)
    api.answers = lambda r: _body([_item(int(r.url.params["Page"]))], pages=99)
    assert len(await _list(_search(), 500)) == 3 and len(api.requests) == 3


@pytest.mark.asyncio
async def test_no_results(api, key):
    api.answers = {1: _body([], pages=0)}
    assert await _list(_search()) == []
    api.answers = {1: {"SearchResult": {"SearchResultCount": 0, "SearchResultItems": None}}}
    assert await _list(_search()) == []


# ── errors ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("answer,said", [
    (httpx.Response(401), "refused the API key (HTTP 401)"),
    (httpx.Response(403), "refused the API key (HTTP 403)"),
    (httpx.Response(302, headers={"Location": "https://elsewhere.example/"}), "redirect"),
    (httpx.Response(400), "did not accept this search"),
    (httpx.Response(503), "problem on its side (HTTP 503)"),
    (httpx.Response(200, text="<html>busy</html>"), "could not be read"),
    (httpx.Response(200, json=[]), "could not be read"),
    (httpx.Response(200, json={"SearchResult": {}}), "could not be read"),
    (httpx.Response(200, json={"SearchResult": {"SearchResultItems": "x"}}), "could not be read"),
    (httpx.ConnectTimeout("slow"), "could not be reached (ConnectTimeout)"),
])
@pytest.mark.asyncio
async def test_errors_are_readable_and_start_no_cooldown(api, key, test_db, answer, said):
    api.answers = lambda r: answer
    with pytest.raises(BoardError) as e:
        await _list(_search())
    assert said in str(e.value)
    assert len(api.requests) == 1                    # never asked again, never sent elsewhere
    assert test_db.query(SourceCooldown).count() == 0


@pytest.mark.asyncio
async def test_429_waits_as_long_as_it_says_for_runs_and_tests(api, key, test_db):
    api.answers = lambda r: httpx.Response(429, headers={"Retry-After": "7200"})
    with pytest.raises(BoardError, match="slow down .HTTP 429.; it is not asked again before"):
        await _list(_search())
    from backend.scraper.orchestrator import cooldown_sources
    mine, = cooldown_sources(_search())
    until = cooldown.cooling()[mine]["until"]
    assert timedelta(minutes=115) < until - datetime.now(timezone.utc) < timedelta(minutes=125)
    out = await usajobs.preview(_search(), test_db)
    assert "was not asked" in out["source_errors"]["usajobs"] and len(api.requests) == 1
    from backend.scraper.orchestrator import run_search
    assert "was not asked" in (await run_search(_search()))["error"] and len(api.requests) == 1


@pytest.mark.asyncio
async def test_a_page_that_fails_keeps_the_ones_before_it(api, key, test_db, quiet):
    api.answers = {1: _body([_item(i) for i in range(100)], pages=3), 2: httpx.Response(500)}
    with pytest.raises(PartialListing) as e:
        await _list(_search(), 300)
    assert len(e.value.rows) == 100
    search = Search(name="Fed", search_mode="usajobs", search_term="x", results_wanted=300)
    test_db.add(search)
    test_db.commit()
    res = await usajobs.run(search)
    row = res["source_breakdown"]["usajobs"]
    assert res["error"] is None and res["new_jobs"] == 100 and test_db.query(Job).count() == 100
    assert "HTTP 500" in row["error"] and "100 announcements read before that were kept" in row["error"]
    assert row["returned"] == 100
    out = await usajobs.preview(search, test_db)
    assert out["raw_count"] == 100 and out["source_breakdown"] == {"usajobs": 100} and out["source_errors"]["usajobs"]


# ── the key ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_nothing_is_sent_without_a_key_and_an_email(api, test_db):
    with pytest.raises(BoardError, match="save your USAJOBS API key and email in Settings → USAJOBS first; nothing was sent"):
        await _list(_search())
    set_setting(test_db, "usajobs_api_key", SENTINEL)
    with pytest.raises(BoardError, match="save your USAJOBS email in Settings"):
        await _list(_search())
    assert api.requests == []


@pytest.mark.parametrize("bad_key,bad_email", [
    (SENTINEL + "\r\nX-Injected: 1", EMAIL), (SENTINEL + " x", EMAIL), (SENTINEL + "é", EMAIL),
    (SENTINEL, "not an email " + SENTINEL), (SENTINEL, f"{SENTINEL}@x\nA: b")])
@pytest.mark.asyncio
async def test_a_value_that_is_no_header_is_refused_without_being_quoted(api, test_db, bad_key, bad_email):
    set_setting(test_db, "usajobs_api_key", bad_key)
    set_setting(test_db, "usajobs_email", bad_email)
    with pytest.raises(BoardError) as e:
        await _list(_search())
    assert SENTINEL not in str(e.value) and api.requests == []


@pytest.mark.asyncio
async def test_the_key_is_in_no_error_log_or_stored_row(api, key, test_db, quiet, caplog):
    caplog.set_level(logging.DEBUG)
    search = Search(name="Fed", search_mode="usajobs", search_term="private words", results_wanted=300)
    test_db.add(search)
    test_db.commit()
    outcomes = []
    for answer in (httpx.Response(401, text=SENTINEL), httpx.Response(500, text=SENTINEL),
                   httpx.Response(200, text="{" + SENTINEL), httpx.Response(302, headers={"Location": "https://x.example"}),
                   httpx.ConnectError(f"failed with {SENTINEL}"), httpx.Response(200, json=PAGE),
                   httpx.Response(429, text=SENTINEL)):
        api.answers = lambda r, a=answer: a
        outcomes += [await usajobs.run(search), await usajobs.preview(search, test_db)]
    stored = [str(r.__dict__) for m in (Job, JobSighting, ScrapeLog, SourceCooldown) for r in test_db.query(m)]
    seen = "\n".join([caplog.text, json.dumps(outcomes, default=str), *stored])
    assert test_db.query(Job).count() == 3 and "HTTP 401" in seen
    assert SENTINEL not in seen and EMAIL not in seen


def test_the_key_is_masked_and_the_section_is_never_shared(api_client, test_db):
    from backend.accounts.settings import SETTING_SECTIONS
    test_db.add(Setting(key="dashboard_api_key", value=""))
    test_db.commit()
    assert api_client.patch("/api/settings", json={"usajobs_api_key": SENTINEL, "usajobs_email": EMAIL}).status_code == 200
    got = api_client.get("/api/settings")
    assert got.json()["usajobs_api_key"] == "•" * 6 and got.json()["usajobs_email"] == EMAIL
    assert SENTINEL not in got.text
    assert SETTING_SECTIONS["usajobs"]["scope"] == "own_always"


@pytest.fixture
def member(test_db):
    b = Account(name="Partner", role="member")
    test_db.add(b)
    test_db.commit()
    return b.id


@pytest.fixture
def owner(test_db):
    return test_db.query(Account).filter(Account.role == "owner").one().id


def test_a_member_never_gets_the_owners_key(api, key, test_db, owner, member, monkeypatch):
    from backend.models.db import SectionPolicy
    monkeypatch.setenv("USAJOBS_API_KEY", "env-key")
    monkeypatch.setenv("USAJOBS_EMAIL", "env@example.test")
    with use_account(owner):
        assert usajobs._credentials() == (SENTINEL, EMAIL)
    # Not even with an "inherit" row, which the API does not let anybody write for this section.
    test_db.add(SectionPolicy(account_id=member, section="usajobs", mode="inherit"))
    test_db.commit()
    with use_account(member), pytest.raises(BoardError, match="save your USAJOBS API key and email"):
        usajobs._credentials()
    for k, v in (("usajobs_api_key", "member-key"), ("usajobs_email", "m@example.test")):
        test_db.add(Setting(key=k, value=v, account_id=member))
    test_db.commit()
    with use_account(member):
        assert usajobs._credentials() == ("member-key", "m@example.test")


def test_the_owner_falls_back_to_the_environment_and_a_file(api, test_db, owner, monkeypatch, tmp_path):
    monkeypatch.setenv("USAJOBS_EMAIL", "env@example.test")
    monkeypatch.setenv("USAJOBS_API_KEY", "env-key")
    with use_account(owner):
        assert usajobs._credentials() == ("env-key", "env@example.test")
        secret = tmp_path / "usajobs"
        secret.write_text("file-key\n", encoding="utf-8")
        monkeypatch.setenv("USAJOBS_API_KEY_FILE", str(secret))
        assert usajobs._credentials()[0] == "file-key"
        monkeypatch.setenv("USAJOBS_API_KEY_FILE", str(tmp_path / "missing"))
        with pytest.raises(BoardError, match="USAJOBS_API_KEY_FILE") as e:
            usajobs._credentials()
        assert str(tmp_path) not in str(e.value)


# ── one announcement ─────────────────────────────────────────────────────────

def _fixture_row(n=0, **descriptor):
    item = copy.deepcopy(PAGE["SearchResult"]["SearchResultItems"][n])
    item["MatchedObjectDescriptor"].update(descriptor)
    return usajobs._row(item)


def test_a_full_announcement():
    r = _fixture_row()
    assert (r["title"], r["company"], r["ref"]) == ("IT Specialist (Network)", "Bureau of Example Networks", "900000101")
    assert r["url"] == "https://www.usajobs.gov/GetJob/ViewDetails/900000101"
    assert r["location"] == "Arlington, Virginia; Denver, Colorado"
    assert (r["salary_min"], r["salary_max"]) == (99908, 154479)
    f = r["facts"]
    assert (f["pay_min"], f["pay_max"], f["pay_currency"], f["pay_period"]) == (99908, 154479, "USD", "year")
    assert f["requisition_id"] == "ZZ-DEMO-27-1001-DE"
    # 11:59 pm Eastern in winter is 04:59 UTC the next day
    assert f["closes_at"].isoformat().startswith("2099-01-16T04:59:59")
    assert r["posted"] == "2099-01-04T05:00:00+00:00"
    text = r["description"]
    for line in ("Announcement number: ZZ-DEMO-27-1001-DE", "USAJOBS control number: 900000101",
                 "Agency: Bureau of Example Networks, Department of Synthetic Affairs",
                 "Occupational series: 2210 Information Technology Management",
                 "Grade: GS-12 to GS-13 (the range announced; the grade offered depends on what the agency verifies)",
                 "Pay: $99,908 to $154,479 per year (the range announced, not an offer)",
                 "Places: Arlington, Virginia; Denver, Colorado",
                 "Opens: 2099-01-04", "Closes: 2099-01-15 (USAJOBS dates are Eastern Time)",
                 "Hiring paths (who may apply): The public, Veterans, fed-example",
                 "Eligibility stated: Anyone the announcement names",
                 "Security clearance required: Top Secret",
                 "Plan network changes.\nAnswer outages.",
                 "Qualifications\nOne year of specialized experience running enterprise networks."):
        assert line in text, line
    assert "Not given in the search result" not in text


def test_hourly_pay_remote_and_a_clearance_code_without_a_documented_name():
    r = _fixture_row(1)
    assert r["company"] == "Department of Synthetic Affairs"        # the agency was not given
    assert (r["salary_min"], r["facts"]["pay_min"], r["facts"]["pay_period"]) == (None, 31.5, "hour")
    assert (r["location"], r["arrangement"]) == ("Remote, United States", "remote")
    assert r["facts"]["closes_at"].isoformat() == "2099-07-02T03:59:00+00:00"      # a day alone ends at its end
    assert "Pay: $31.50 to $40 per hour" in r["description"]
    assert "Security clearance required: USAJOBS code 2" in r["description"]
    assert "Application link: https://apply.agency.example/start/77" in r["description"]


def test_what_is_missing_stays_unknown_and_is_named():
    from backend.analyzer.posting_facts import read_clearance
    r = _fixture_row(2)
    assert r["company"] == "" and "USAJOBS" not in (r["company"], r["location"])
    assert r["facts"] == {"requisition_id": None, "closes_at": None, "employment_type": []} and r["posted"] is None
    assert ("Not given in the search result, see the announcement: hiring paths, clearance level, closing date, pay"
            in r["description"])
    assert read_clearance(r["description"]) is None


@pytest.mark.parametrize("code,name", [("0", "Not Required"), ("3", "Top Secret"), (5, "Q Access Authorization"),
                                       ("6", "USAJOBS code 6"), ("Secret", "Secret")])
def test_clearance_is_quoted(code, name):
    assert usajobs._clearance({"SecurityClearance": code}) == name


@pytest.mark.parametrize("junk", [
    {}, None, "x", [], {"MatchedObjectDescriptor": None}, {"MatchedObjectDescriptor": {"PositionTitle": "T"}},
    {"MatchedObjectDescriptor": {"PositionTitle": "T", "PositionURI": "https://usajobs.gov.evil.example/job/1"}},
    {"MatchedObjectDescriptor": {"PositionTitle": "T", "PositionURI": "javascript:alert(1)"}}])
def test_a_result_without_a_title_or_an_announcement_link_is_left_out(junk):
    assert usajobs._row(junk) is None


def test_fields_of_another_type_do_not_break_the_row():
    odd = {k: v for k in ("PositionLocation", "PositionRemuneration", "JobCategory", "JobGrade", "PositionSchedule",
                          "OrganizationName", "QualificationSummary", "ApplicationCloseDate", "PublicationStartDate",
                          "ApplyURI", "UserArea") for v in (7,)}
    assert _fixture_row(0, **odd)["title"]
    assert _fixture_row(0, **{k: [None, {}, "x", 3] for k in odd})["title"]
    assert _fixture_row(0, PositionRemuneration=[{"MinimumRange": "n/a"}], UserArea={"Details": []})["facts"].get("pay_min") is None
    r = _fixture_row(0, PositionRemuneration=[{"MinimumRange": "500", "MaximumRange": "900", "RateIntervalCode": "BW"}])
    assert r["facts"]["pay_period"] is None and r["salary_min"] is None and "$500 to $900 (BW)" in r["description"]


# ── a run ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_run_stores_the_announcements_and_a_second_one_only_sees_them(api, key, test_db, quiet):
    api.answers = {1: PAGE}
    search = Search(name="Fed", search_mode="usajobs", search_term="network", hours_old=24)
    test_db.add(search)
    test_db.commit()
    res = await usajobs.run(search)
    assert (res["new_jobs"], res["error"]) == (3, None)
    assert res["source_breakdown"]["usajobs"] == {"seen": 3, "new": 3, "returned": 3}
    test_db.expire_all()
    job = test_db.query(Job).filter(Job.requisition_id == "ZZ-DEMO-27-1001-DE").one()
    assert (job.source, job.company, job.posting_key, job.link_kind, job.apply_url, job.salary_source) == (
        "usajobs", "Bureau of Example Networks", "usajobs:900000101", "direct", None, "posting")
    assert (job.employment_type, job.clearance, job.clearance_evidence, job.pay_period) == (
        "fulltime", "top_secret", "Security clearance required: Top Secret", "year")
    # The public and the federal-employee announcement of one role: two numbers, two applications.
    other = test_db.query(Job).filter(Job.requisition_id == "ZZ-DEMO-27-1001-MP").one()
    assert job.status == other.status == "new"
    sight = test_db.query(JobSighting).filter(JobSighting.job_id == job.id).one()
    assert (sight.source, sight.source_job_id) == ("usajobs", "900000101")
    job.status, job.saved = "applied", True
    test_db.commit()
    again = await usajobs.run(search)
    assert (again["new_jobs"], again["jobs_found"], test_db.query(Job).count()) == (0, 3, 3)
    test_db.expire_all()
    assert (test_db.get(Job, job.id).status, test_db.query(JobSighting).filter_by(job_id=job.id).one().times_seen) == ("applied", 2)


@pytest.mark.asyncio
async def test_a_row_is_dropped_only_for_what_it_states_itself(api, key, test_db):
    now = datetime.now(timezone.utc)
    pay = lambda lo, hi: [{"MinimumRange": lo, "MaximumRange": hi, "RateIntervalCode": "PA"}]
    api.answers = {1: _body([
        _item(1, PositionRemuneration=pay("40000", "50000")), _item(2, PositionRemuneration=pay("200000", "210000")),
        _item(3, PositionRemuneration=pay("80000", "120000")), _item(4),
        _item(5, PublicationStartDate=(now - timedelta(days=30)).isoformat()),
        _item(6, PublicationStartDate=(now - timedelta(days=6)).isoformat())])}
    out = await usajobs.preview(_search(hours_old=24, source_options={
        "pay_min": 90000, "pay_max": 150000, "posted_within_days": 7}), test_db)
    assert {j["title"]: j["reason"] for j in out["jobs"]} == {
        "Analyst 1": "Pay range ends at $50,000, below $90,000", "Analyst 2": "Pay range starts at $200,000, above $150,000",
        "Analyst 3": None, "Analyst 4": None, "Analyst 5": "Posted more than 7 days ago", "Analyst 6": None}
    assert out["config"]["source_options"]["pay_min"] == 90000


@pytest.mark.parametrize("url,expected", [
    ("https://www.usajobs.gov/job/900000101", "usajobs:900000101"),
    ("https://www.usajobs.gov:443/GetJob/ViewDetails/900000101?PostingChannelID=1", "usajobs:900000101"),
    ("https://www.usajobs.gov/Search/Results?k=1", None), ("https://notusajobs.gov/job/900000101", None)])
def test_posting_key(url, expected):
    assert posting_key(url) == expected
    assert is_employer_key("usajobs:900000101") and READER_VERSION == 13     # no re-key of stored jobs


# ── options and the API ──────────────────────────────────────────────────────

def test_options_are_checked_against_a_list():
    assert O.normalize("usajobs", {"series": "2210, 1550;2210", "hiring_paths": ["vet", "public"], "clearances": [3, "0"],
                                   "agencies": "he38", "pay_min": "90,000", "pay_max": None, "posted_within_days": 0}) == {
        "series": ["2210", "1550"], "hiring_paths": ["public", "vet"], "clearances": ["0", "3"],
        "agencies": ["HE38"], "pay_min": 90000}
    assert O.normalize("usajobs", {"series": []}) is None and O.normalize("keyword", None) is None
    for bad, said in (({"Keyword": "x"}, "Unknown source option"), ({"series": ["22x"]}, "is not a code"),
                      ({"hiring_paths": ["everyone"]}, "is not one of"), ({"clearances": ["9"]}, "is not one of"),
                      ({"agencies": ["A&b=1"]}, "is not a code"), ({"pay_min": -1}, "must be from"),
                      ({"pay_min": 2, "pay_max": 1}, "above the highest"), ({"pay_min": True}, "whole number"),
                      ({"posted_within_days": 61}, "from 0 to 60"), ({"series": [str(i) for i in range(1000, 1011)]}, "at most 10"),
                      ({"series": {"a": 1}}, "list of codes"), (["x"], "must be an object")):
        with pytest.raises(ValueError, match=said):
            O.normalize("usajobs", bad)


def test_config_error_needs_something_to_ask_for():
    empty = "USAJOBS needs a keyword, an occupational series or an agency before it can run"
    assert M.config_error(Search(search_mode="usajobs")) == empty
    assert M.config_error(Search(search_mode="usajobs", source_options={"pay_min": 1})) == empty
    for ok in ({"search_term": "x"}, {"source_options": {"series": ["2210"]}}, {"source_options": {"agencies": ["ZZ"]}}):
        assert M.config_error(Search(search_mode="usajobs", **ok)) is None


@pytest.fixture
def open_client(api_client, test_db):
    test_db.add(Setting(key="dashboard_api_key", value=""))
    test_db.commit()
    return api_client


def test_a_new_or_switched_search_starts_paused_and_keeps_its_options(open_client):
    made = open_client.post("/api/searches", json={"name": "Fed", "search_mode": "usajobs", "search_term": "network",
                                                   "source_options": {"series": ["2210"]}}).json()
    assert (made["active"], made["source_options"]) == (False, {"series": ["2210"]})
    url = f"/api/searches/{made['id']}"
    assert open_client.patch(url, json={"active": True, "source_options": {"series": "2210 0854"}}).json()["source_options"] == {
        "series": ["2210", "0854"]}
    bad = open_client.patch(url, json={"source_options": {"series": ["x"]}, "name": "changed"})
    assert bad.status_code == 422 and "Occupational series" in bad.json()["detail"]
    assert next(s for s in open_client.get("/api/searches").json() if s["id"] == made["id"])["name"] == "Fed"
    away = open_client.patch(url, json={"search_mode": "himalayas"}).json()
    assert (away["source_options"], away["active"]) == (None, True)
    assert open_client.patch(url, json={"search_mode": "usajobs"}).json()["active"] is False
    assert open_client.post("/api/searches", json={"name": "k", "search_term": "x", "source_options": {"series": ["2210"]}}
                            ).status_code == 422
    assert open_client.post("/api/searches", json={"name": "k", "search_term": "x", "source_options": None}).json()["active"] is True


def test_a_copy_for_another_account_is_paused(test_db, owner, member):
    from backend.accounts.admin import _search_copy
    row = Search(name="Fed", search_mode="usajobs", search_term="x", active=True, source_options={"series": ["2210"]})
    copy_ = _search_copy(row, Search, member)
    assert (copy_.active, copy_.source_options) == (False, {"series": ["2210"]})


def test_the_key_and_email_are_not_copied_to_a_new_account():
    from backend.accounts.admin import _is_personal
    assert _is_personal("usajobs_api_key") and _is_personal("usajobs_email")


@pytest.mark.parametrize("typed,stored", [("90,000", 90000), ("1 250 000", None), ("90 000", 90000), ("45,50", None), ("9,00,000", None)])
def test_a_comma_in_a_pay_filter_only_groups_thousands(typed, stored):
    from backend.scraper import source_options
    try:
        got = source_options.normalize("usajobs", {"pay_min": typed})["pay_min"]
    except ValueError:
        got = None
    assert got == stored
