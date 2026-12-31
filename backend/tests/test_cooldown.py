"""A board that refused is left alone for a while (scraper/_shared/cooldown.py)."""
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from backend.accounts.context import use_account
from backend.models.db import Account, Job, ScrapeLog, Search, Setting, SourceCooldown
from backend.scraper import orchestrator as orch
from backend.scraper._shared import cooldown as cd
from backend.scraper._shared import job_boards

NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)


def test_retry_after_is_honored_as_sent(test_db):
    assert cd.refused("indeed", 429, "120", NOW) == NOW + timedelta(seconds=120)
    assert cd.refused("google", 429, "Fri, 01 Jan 2027 15:00:00 GMT", NOW) == NOW + timedelta(hours=3)


def test_without_a_header_each_refusal_waits_longer_up_to_a_day(test_db):
    waits = []
    now = NOW
    for _ in range(7):
        until = cd.refused("linkedin", 429, None, now)
        waits.append((until - now).total_seconds() / 3600)
        now = until
    assert waits == [1, 2, 4, 8, 16, 24, 24]


def test_a_shorter_answer_never_shortens_the_wait(test_db):
    first = cd.refused("linkedin", 403, None, NOW)
    assert cd.refused("linkedin", 429, "5", NOW) == first


@pytest.mark.parametrize("status", [200, 404, 500, 503])
def test_other_statuses_start_none(test_db, status):
    assert cd.refused("indeed", status) is None
    assert cd.cooling() == {}


def test_cooling_names_only_boards_still_waiting(test_db):
    cd.refused("indeed", 429, "60", NOW)
    cd.refused("google", 429, "7200", NOW)
    assert set(cd.cooling(["indeed", "google", "linkedin"], NOW)) == {"indeed", "google"}
    later = cd.cooling(["indeed", "google"], NOW + timedelta(minutes=5))
    assert set(later) == {"google"} and later["google"]["reason"] == "HTTP 429"
    assert cd.cooling([], NOW) == {}
    assert cd.cooldown_text(later["google"]) == "waiting until 2027-01-01 14:00 UTC after HTTP 429"


def test_an_answer_resets_the_row_of_refusals_once_the_wait_is_over(test_db):
    past = datetime.now(timezone.utc) - timedelta(days=2)
    cd.refused("indeed", 429, None, past)
    cd.answered("indeed")
    assert test_db.query(SourceCooldown).count() == 0
    cd.refused("indeed", 429)
    cd.answered("indeed")                 # still waiting: a request already in flight must not end it
    assert "indeed" in cd.cooling()


@pytest.mark.parametrize("value,expected", [("", None), (None, None), ("soon", None), ("-5", 0), ("30", 30), ("1.5", 1.5)])
def test_retry_after_forms(value, expected):
    got = cd.parse_retry_after(value, NOW)
    assert (got.total_seconds() if got is not None else None) == expected


def test_a_board_that_served_first_was_not_refused_in_a_row(test_db):
    for n in range(3):
        now = NOW + timedelta(days=n)
        assert cd.refused("linkedin", 429, None, now, served=True) == now + timedelta(hours=1)
    assert cd.refused("linkedin", 429, None, NOW + timedelta(days=4)) == NOW + timedelta(days=4, hours=2)


# ── every source remembers a refusal ─────────────────────────────────────────

@pytest.fixture
def refusing(monkeypatch):
    """Every site answers `refusing.status` with Retry-After: 7200; no request leaves the process."""
    class Site:
        requests, status = [], 429

        def answer(self, url):
            self.requests.append(str(url))
            return httpx.Response(self.status, headers={"Retry-After": "7200"}, text="busy",
                                  request=httpx.Request("GET", str(url)))
    site = Site()
    site.requests = []

    async def handle(self, request):
        return site.answer(request.url)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)

    class Session:                                      # curl_cffi, for the two sites behind a check
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, **kw):
            return site.answer(url)
    from backend.scraper.sources import hiring_cafe, jobright, remote_rocketship, trulyremote
    monkeypatch.setattr(hiring_cafe, "_session", Session)
    monkeypatch.setattr(remote_rocketship, "_session", Session)
    monkeypatch.setitem(trulyremote._roster_cache, "rows", None)

    async def signed_in(**kw):
        return "session"
    monkeypatch.setattr(jobright, "_ensure_session", signed_in)
    return site


CAFE = "https://hiring.cafe/?searchState=%7B%7D"
ROCKET = "https://www.remoterocketship.com/remote-jobs/?page=1"


@pytest.mark.parametrize("status", [429, 403])
@pytest.mark.parametrize("fields", [
    {"search_mode": "himalayas"}, {"search_mode": "eluta"}, {"search_mode": "freehire"},
    {"search_mode": "caribbeanjobs"}, {"search_mode": "trulyremote"},
    {"search_mode": "hiring_cafe", "direct_url": CAFE}, {"search_mode": "remote_rocketship", "direct_url": ROCKET},
    {"search_mode": "jobright", "search_term": None}, {"search_mode": "jobright"},
    *({"search_mode": "creative", "sources": [b]} for b in
      ("behance", "hollylist", "wanacreate", "dribbble", "artstation", "workwithindies")),
], ids=lambda f: "-".join([f["search_mode"], *f.get("sources", []), *(["feed"] if "search_term" in f else [])]))
@pytest.mark.asyncio
async def test_a_source_that_refused_is_left_alone_for_as_long_as_it_says(test_db, refusing, fields, status):
    refusing.status = status
    search = Search(name="S", active=True, **{"search_term": "nurse", **fields})
    test_db.add(search)
    test_db.commit()
    first = await orch.run_search(search)
    asked = len(refusing.requests)
    assert asked and not first["new_jobs"]
    board, = orch.cooldown_sources(search)
    entry = cd.cooling()[board]
    wait = (entry["until"] - datetime.now(timezone.utc)).total_seconds()
    assert 7100 < wait <= 7200 and entry["hits"] == 1 and entry["reason"] == f"HTTP {status}"
    again = await orch.run_search(search)
    assert len(refusing.requests) == asked and again["not_asked"]
    said = again["error"] + str(again.get("source_breakdown"))
    assert "waiting until" in said


@pytest.mark.asyncio
async def test_one_refusing_board_of_several_is_left_out_and_the_others_go_on(test_db, monkeypatch):
    from backend.scraper.sources import creative
    asked = []

    def board(key, refuses):
        async def listing(client, search, limit):
            asked.append(key)
            if refuses:
                raise job_boards.BoardError("HTTP 429 from it", httpx.Response(429, headers={"Retry-After": "600"}))
            return []
        return job_boards.Board(key, listing)
    monkeypatch.setattr(creative, "BOARDS", {"behance": board("behance", True), "dribbble": board("dribbble", False)})
    search = Search(name="C", search_mode="creative", search_term="x", sources=["behance", "dribbble"], active=True)
    test_db.add(search)
    test_db.commit()
    await orch.run_search(search)
    out = await orch.run_search(search)
    assert asked == ["behance", "dribbble", "dribbble"] and "not_asked" not in out
    assert out["source_breakdown"]["behance"]["error"].startswith("waiting until")
    assert out["source_breakdown"]["dribbble"] == {"seen": 0, "new": 0, "returned": 0}
    tested = await creative.preview(search, test_db)
    assert list(tested["source_errors"]) == ["behance"] and asked[3:] == ["dribbble"]


@pytest.mark.asyncio
async def test_job_pages_stop_at_a_429_and_the_listing_counts_as_served(test_db):
    asked = []

    async def detail(client, row):
        asked.append(row["url"])
        raise job_boards.BoardError("HTTP 429", httpx.Response(429))
    boards = {"behance": job_boards.Board("Behance", None, detail)}
    cd.refused("behance", 429, None, datetime.now(timezone.utc) - timedelta(days=2))
    rows = [job_boards.make_row(title=str(i), url=f"https://b.test/{i}", source="behance") for i in range(12)]
    await job_boards._fill_details(None, rows, boards)
    assert len(asked) <= job_boards._DETAIL_CONCURRENCY and all(r["detail_error"] for r in rows)
    assert cd.cooling()["behance"]["hits"] == 1


@pytest.mark.parametrize("name", ["hiring_cafe", "remote_rocketship"])
@pytest.mark.asyncio
async def test_a_refusal_after_some_pages_is_remembered_too(test_db, monkeypatch, name):
    import importlib
    source = importlib.import_module(f"backend.scraper.sources.{name}")
    tests = importlib.import_module(f"backend.tests.test_{name}_source")
    hits = [getattr(tests, "_hit", None) or tests._job][0]
    first = 0 if name == "hiring_cafe" else 1
    site = tests.FakeSession({first: (200, tests._page([hits(i) for i in range(20)])), first + 1: (429, "")})
    monkeypatch.setattr(source, "_session", lambda: site)
    monkeypatch.setattr(source, "_GAP", 0)
    search = Search(search_mode=name, direct_url=tests.LINK, results_wanted=100, hours_old=0)
    assert len(await source._list(None, search, 100)) == 20
    assert cd.cooling()[name]["hits"] == 1


@pytest.mark.asyncio
async def test_levels_fyi_remembers_a_refusal(test_db, monkeypatch):
    from types import SimpleNamespace
    from backend.scraper.sources import levelsfyi

    async def _nothing(*a):
        return None

    async def refused(*a, **k):
        return SimpleNamespace(status=429, headers={"retry-after": "7200"})

    class Page:
        async def title(self):
            return "Busy"

    async def page(*a):
        return Page()
    monkeypatch.setattr(levelsfyi, "_new_page", page)
    monkeypatch.setattr(levelsfyi, "_close_page", _nothing)
    monkeypatch.setattr(levelsfyi, "guarded_goto", refused)
    with pytest.raises(levelsfyi.LevelsFyiPageError, match="429"):
        await levelsfyi._scrape_levelsfyi("https://www.levels.fyi/jobs", browser=object())
    assert cd.cooling()["levels_fyi"]["until"] > datetime.now(timezone.utc) + timedelta(minutes=110)


@pytest.fixture
def member(test_db):
    account = Account(name="Partner", role="member")
    test_db.add(account)
    test_db.commit()
    return account.id


@pytest.mark.asyncio
async def test_linkedin_refuses_one_accounts_session_not_the_others(test_db, member, monkeypatch):
    """After the wait in the run itself, the second 429 leaves LinkedIn Personal alone."""
    from types import SimpleNamespace
    from backend.scraper.sources import linkedin_personal as lp

    class Page:
        url = "https://www.linkedin.com/jobs/collections/recommended/"

        async def goto(self, url, **kw):
            return SimpleNamespace(status=429, headers={"retry-after": "7200"})

        async def title(self):
            return "429 Too Many Requests"

    async def no_wait(_seconds):
        return None
    monkeypatch.setattr(lp.asyncio, "sleep", no_wait)
    with pytest.raises(lp.LinkedInRateLimitError):
        await lp._scrape_collection(Page(), Page.url, "recommended")
    search = Search(name="L", search_mode="linkedin_personal", sources=["recommended"], active=True)
    test_db.add(search)
    test_db.commit()
    assert "was not asked" in orch.left_alone(search)
    with use_account(member):
        theirs = Search(name="L", search_mode="linkedin_personal", sources=["recommended"], active=True)
        test_db.add(theirs)
        test_db.commit()
        assert orch.left_alone(theirs) is None


@pytest.fixture
def api(api_client, test_db):
    test_db.add(Setting(key="dashboard_api_key", value=""))
    test_db.commit()
    return api_client


def test_the_limit_of_one_accounts_key_is_its_own_and_names_nobody(api, test_db, member):
    mine = Search(name="Fed", search_mode="usajobs", search_term="x")
    test_db.add(mine)
    test_db.commit()
    until = cd.refused(orch.cooldown_sources(mine)[0], 429, "7200")
    with use_account(member):
        theirs = Search(name="Fed", search_mode="usajobs", search_term="x")
        test_db.add(theirs)
        test_db.commit()
        assert orch.left_alone(theirs) is None
        cd.refused(orch.cooldown_sources(theirs)[0], 429, "60")
    keys = {r.source for r in test_db.query(SourceCooldown).all()}
    assert len(keys) == 2 and all(len(k) <= 60 for k in keys)
    assert not any(str(a.id) in k or a.id.hex in k or a.name in k for a in test_db.query(Account).all() for k in keys)
    from backend.tests.r4_support import account_token
    api.headers["X-Account-Token"] = account_token(mine.account_id)
    entry = {"source": "usajobs", "label": "USAJOBS", "until": until.isoformat(), "reason": "HTTP 429"}
    row, = [s for s in api.get("/api/searches").json() if s["id"] == str(mine.id)]
    assert row["cooldowns"] == [entry]
    assert api.get("/api/searches/source-health").json()["cooldowns"] == [entry]


def test_a_test_does_not_ask_a_source_that_is_waiting(api, test_db, refusing):
    import time
    cd.refused("freehire", 429, "7200")
    sid = api.post("/api/searches", json={"name": "F", "search_mode": "freehire", "search_term": "x"}).json()["id"]
    run = api.post(f"/api/searches/{sid}/test").json()["run_id"]
    for _ in range(50):
        out = api.get(f"/api/searches/test-result/{run}")
        if out.status_code == 200:
            break
        time.sleep(0.05)
    assert "freehire.me was not asked: waiting until" in out.text and refusing.requests == []


@pytest.mark.asyncio
async def test_the_other_subscribers_of_a_fetch_still_get_what_it_brought(test_db, monkeypatch):
    """The listing came, then a job page was refused: a search that shares the listing needs no
    request for it, so the wait does not keep it out."""
    from backend.scraper.sources import trulyremote
    from backend.scraper.targets import SharedFetch
    ran = []

    async def run(search, shared=None):
        ran.append(await shared.get(None))
        return {"jobs_found": 1, "new_jobs": 1, "error": None, "duration": 0}
    monkeypatch.setattr(trulyremote, "run", run)
    shared = SharedFetch(("trulyremote",))

    async def listing():
        return ["row"]
    await shared.get(listing)
    cd.refused("trulyremote", 429)
    search = Search(name="T", search_mode="trulyremote")
    test_db.add(search)
    test_db.commit()
    assert (await orch.run_search(search, shared=shared))["new_jobs"] == 1 and ran == [["row"]]
    assert (await orch.run_search(search, shared=SharedFetch(("trulyremote",))))["not_asked"]


# ── a source that stops part way ─────────────────────────────────────────────

@pytest.fixture
def one_page_then(monkeypatch):
    """Page 1 of a board answers with jobs, the next one `last`; returns the pages asked."""
    import time as clock
    from backend.tests import test_creative_source as creative_tests

    async def analyzed(job, db=None, arrangement=None):
        return None
    monkeypatch.setattr(job_boards, "analyze_inline", analyzed)
    now = clock.time()

    def himalayas(request):
        jobs = [{"title": f"E{i}", "companyName": "A", "applicationLink": f"https://himalayas.app/j/{i}",
                 "pubDate": now, "description": "text"} for i in range(20)]
        return int(request.url.params["page"]), {"jobs": jobs}

    def artstation(request):
        jobs = [{"title": f"E{i}", "company_name": "A", "hash_id": f"h{i}", "description": "text"} for i in range(100)]
        return int(request.url.params["page"]), {"data": jobs}

    def wanacreate(request):
        if request.url.path.endswith("/config"):
            return 1, {"api_key": "k", "endpoint": "https://search.wanacreate.art"}
        docs = [{"document": {"id": f"w{i}", "title": f"E{i}", "description": "text"}} for i in range(100)]
        return int(request.url.params["page"]), {"found": 200, "hits": docs}

    def freehire(request):
        jobs = [{"title": f"E{i}", "company": "A", "public_slug": f"s{i}", "url": f"https://acme.test/{i}",
                 "description": "text"} for i in range(100)]
        return 1 + int(request.url.params["offset"]) // 100, {"data": jobs, "meta": {"total": 300}}

    sites = creative_tests.FakeSites()
    sites.behance_pages[2] = []

    def behance(request):
        answer = sites(request)
        page = (json.loads(request.content).get("variables") or {}).get("page", 1) if request.content else 1
        return page, answer

    def start(name, last):
        asked = []

        def handler(request):
            page, body = {"himalayas": himalayas, "artstation": artstation, "wanacreate": wanacreate,
                          "freehire": freehire, "behance": behance}[name](request)
            asked.append(page)
            if page > 1:
                if isinstance(last, Exception):
                    raise last
                return httpx.Response(last)
            return body if isinstance(body, httpx.Response) else httpx.Response(200, json=body)
        client = httpx.AsyncClient
        monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(
            **{**kw, "transport": httpx.MockTransport(handler), "mounts": None}))
        return asked
    return start


def _part_way(name, test_db):
    fields = {"search_mode": name} if name in ("himalayas", "freehire") else {"search_mode": "creative", "sources": [name]}
    search = Search(name="S", active=True, search_term="x", results_wanted=300, hours_old=0, company_exclude=[], **fields)
    test_db.add(search)
    test_db.commit()
    return search


@pytest.mark.parametrize("name,jobs", [("himalayas", 20), ("artstation", 100), ("wanacreate", 100), ("behance", 2),
                                       ("freehire", 100)])
@pytest.mark.asyncio
async def test_a_board_that_refuses_a_later_page_keeps_the_first_and_was_not_refused_in_a_row(
        test_db, one_page_then, name, jobs):
    asked = one_page_then(name, 429)
    search = _part_way(name, test_db)
    for run in range(3):
        out = await orch.run_search(search)
        assert out["error"] is None and out["new_jobs"] == (0 if run else jobs) and 2 in asked
        test_db.expire_all()
        row = test_db.get(SourceCooldown, name)
        assert row.hits == 1
        row.until = datetime.now(timezone.utc) - timedelta(seconds=1)       # the wait is over
        test_db.commit()
    assert test_db.query(Job).count() == jobs
    assert all(j.description for j in test_db.query(Job))


@pytest.mark.parametrize("last", [500, httpx.ReadTimeout("slow")], ids=["500", "timeout"])
@pytest.mark.asyncio
async def test_a_listing_that_breaks_off_keeps_its_jobs_and_says_so(test_db, one_page_then, last):
    one_page_then("himalayas", last)
    out = await orch.run_search(_part_way("himalayas", test_db))
    assert out["new_jobs"] == 20 and cd.cooling() == {}
    assert out["source_breakdown"]["himalayas"]["error"].endswith("The 20 jobs read before that were kept")


@pytest.mark.asyncio
async def test_one_refused_hollylist_market_leaves_the_other_its_jobs(test_db, monkeypatch):
    from backend.scraper.sources import creative

    async def gql(client, url, query, variables, headers=None):
        if variables["market"] == "europe":
            raise job_boards.BoardError("HTTP 429", httpx.Response(429))
        return {"getJobs": {"jobs": [{"slugUrl": f"j{i}", "title": f"T{i}", "organization": "A", "isPublic": True,
                                      "dateAdded": f"2026-10-0{i}", "location": {}} for i in (3, 2, 1)]}}
    monkeypatch.setattr(creative, "_gql", gql)
    search = Search(search_mode="creative", search_term="x", sources=["hollylist"], results_wanted=50)
    cd.refused("hollylist", 429, None, datetime.now(timezone.utc) - timedelta(days=2))
    rows, breakdown = await job_boards._collect(None, search, {"hollylist": creative.BOARDS["hollylist"]}, 2)
    assert [r["title"] for r in rows] == ["T3", "T2"] and breakdown["hollylist"]["error"].startswith("HTTP 429")
    assert cd.cooling()["hollylist"]["hits"] == 1


@pytest.mark.asyncio
async def test_job_pages_not_read_after_a_429_leave_their_jobs_for_the_next_run(test_db):
    """A feed snippet is no reason to store such a job: its page would never be read."""
    async def detail(client, row):
        raise job_boards.BoardError("HTTP 429", httpx.Response(429))
    boards = {"eluta": job_boards.Board("Eluta", None, detail)}
    rows = [job_boards.make_row(title=str(i), url=f"https://b.test/{i}", source="eluta", description="snippet")
            for i in range(6)]
    breakdown = {"eluta": {"seen": 6, "new": 0}}
    await job_boards._fill_details(None, rows, boards)
    assert job_boards._defer_failed_details(rows, breakdown) == [] and breakdown["eluta"]["deferred"] == 6


@pytest.mark.asyncio
async def test_a_linkedin_collection_that_gave_jobs_ends_the_row_of_refusals(test_db, monkeypatch):
    from backend.scraper.sources import linkedin_personal as lp

    class Page:
        url = "https://www.linkedin.com/jobs/collections/recommended/"

        async def goto(self, url, **kw):
            return None

        async def title(self):
            return "Jobs"

        async def evaluate(self, script):
            return ""
    pages = [[{"job_id": "1"}], []]

    async def cards(page, seen, name):
        return pages.pop(0)

    async def no_wait(_seconds):
        return None
    monkeypatch.setattr(lp, "_scrape_page_with_clicks", cards)
    monkeypatch.setattr(lp.asyncio, "sleep", no_wait)
    key = cd.own_key("linkedin_personal")
    cd.refused(key, 429, None, datetime.now(timezone.utc) - timedelta(days=60))
    assert len(await lp._scrape_collection(Page(), Page.url, "recommended")) == 1
    now = datetime.now(timezone.utc)
    assert cd.refused(key, 429, None, now) == now + timedelta(hours=1)


# ── a search that only waits ─────────────────────────────────────────────────

@pytest.fixture
def scheduled(test_db, monkeypatch):
    """`tick()` is one scheduled scrape and its health check; `alerts` what the owner was sent."""
    from backend import scheduler
    from backend.notifier import telegram
    from backend.scraper.sources import himalayas

    class Clockwork:
        alerts, asked, status = [], 0, 403

        async def tick(self):
            since = datetime.now(timezone.utc)
            await orch.run_all()
            await scheduler.check_scrape_health(since=since)
            await scheduler.check_scrape_health()
            test_db.expire_all()

        def wait_is_over(self):
            row = test_db.get(SourceCooldown, "himalayas")
            row.until = datetime.now(timezone.utc) - timedelta(seconds=1)
            test_db.commit()

        def rows(self, search):
            return test_db.query(ScrapeLog).filter(ScrapeLog.search_id == search.id).order_by(ScrapeLog.ran_at).all()
    clockwork = Clockwork()
    clockwork.alerts = []

    async def alert(message):
        clockwork.alerts.append(message)

    async def listing(client, search, limit):
        clockwork.asked += 1
        raise job_boards.BoardError("HTTP 403", httpx.Response(clockwork.status))
    monkeypatch.setattr(telegram, "send_system_alert", alert)
    monkeypatch.setattr(himalayas, "BOARDS", {"himalayas": job_boards.Board("Himalayas", listing)})
    return clockwork


def _daily(test_db, name="Daily"):
    search = Search(name=name, search_mode="himalayas", search_term="x", active=True, run_interval_minutes=1440)
    test_db.add(search)
    test_db.commit()
    return search


@pytest.mark.asyncio
async def test_a_search_that_only_waits_is_written_down_once_and_alerts_nobody(test_db, scheduled):
    cd.refused("himalayas", 403)
    search = _daily(test_db)
    await scheduled.tick()
    row, = scheduled.rows(search)
    assert "Himalayas was not asked: waiting until" in row.error and search.last_run_at is None
    first = (row.id, row.ran_at)
    cd.refused("himalayas", 429, "172800")          # somebody's Test, meanwhile
    for _ in range(4):
        await scheduled.tick()
    row, = scheduled.rows(search)
    assert (row.id, row.ran_at) == first and "after HTTP 429" in row.error
    assert scheduled.alerts == [] and scheduled.asked == 0
    by_hand = await orch._run_search_by_id(str(search.id))
    assert "waiting until" in by_hand["error"] and len(scheduled.rows(search)) == 1
    # once the board is asked again, the next wait is a new one
    scheduled.wait_is_over()
    await scheduled.tick()
    assert scheduled.asked == 1 and [bool(orch.only_waited(r)) for r in scheduled.rows(search)] == [True, False]


@pytest.mark.asyncio
async def test_a_source_that_keeps_refusing_alerts_by_its_refusals_and_shows_in_health(test_db, scheduled):
    from backend.main import get_failing_entities
    asking, starved = _daily(test_db, "Asks first"), _daily(test_db, "Finds it waiting")
    asking.priority, starved.priority = 1, 2
    test_db.commit()
    for refusals in (1, 2, 3):
        asking.last_run_at = None       # due again
        test_db.commit()
        await scheduled.tick()
        await scheduled.tick()
        assert scheduled.asked == refusals and bool(scheduled.alerts) is (refusals == 3)
        if refusals < 3:
            scheduled.wait_is_over()
    assert len(scheduled.rows(asking)) == 3 and len(scheduled.rows(starved)) == 1
    reasons = {s["name"]: s["reason"] for s in get_failing_entities()["searches"]}
    assert set(reasons) == {"Asks first", "Finds it waiting"}
    assert reasons["Finds it waiting"].startswith("Its source keeps refusing: waiting until")


@pytest.mark.asyncio
async def test_one_wait_is_not_a_failing_search(test_db, scheduled):
    from backend.main import get_failing_entities
    cd.refused("himalayas", 429)
    _daily(test_db)
    for _ in range(4):
        await scheduled.tick()
    assert get_failing_entities()["searches"] == []
