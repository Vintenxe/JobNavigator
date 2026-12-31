"""Company addresses: what create and PATCH accept, and what the "Test scrape" reports per address."""
import pytest

from backend.api.routes_companies import test_scrape_company as run_test
from backend.models.db import Company, Setting
from backend.scraper._shared.errors import clean_error_text, readable_fetch_error

GH = "https://boards.greenhouse.io/acme"
LEVER = "https://jobs.lever.co/acme"
UBER = "https://jobs.uber.com/en/jobs/?team=Product"
PAGE = "https://careers.acme.example/openings"


def _job(n, board="gh"):
    return {"title": f"Program Manager {n}", "url": f"https://{board}.example/jobs/{n}"}


@pytest.fixture
def boards(monkeypatch):
    """`boards.answers[url]` is what a handler returns or raises; `boards.browsers` counts launches."""
    import backend.scraper._shared.browser as browser_mod
    from backend.scraper.ats import generic, google, greenhouse, lever, phenom, uber

    class _Boards:
        answers, browsers, pages = {}, 0, []

    b = _Boards()
    b.answers, b.pages = {}, []

    async def handler(url, debug=False, **kw):
        assert debug is True
        answer = b.answers[url]
        if isinstance(answer, Exception):
            raise answer
        return answer

    for mod in (greenhouse, lever, uber, google, phenom):
        monkeypatch.setattr(mod, "scrape", handler)

    class _Closes:
        async def close(self):
            return None
        stop = close

    async def get_browser():
        b.browsers += 1
        return _Closes(), _Closes()

    class _Page:
        url = "about:blank"

        async def goto(self, url, **kw):
            self.url = b.answers.get("lands_on", url)

        async def screenshot(self, **kw):
            b.pages.append(self.url)
            return b"png"

    async def new_page(_browser):
        return _Page()

    async def nothing(*a, **k):
        return None

    async def extract(page, url, max_pages, debug, wait_for_selector=None):
        return (*await handler(url, debug=debug), [])

    monkeypatch.setattr(browser_mod, "_get_browser", get_browser)
    monkeypatch.setattr(browser_mod, "_new_page", new_page)
    monkeypatch.setattr(browser_mod, "_close_page", nothing)
    monkeypatch.setattr(generic, "_setup_route_blocks", nothing)
    monkeypatch.setattr(generic, "_wait_for_content", nothing)
    monkeypatch.setattr(generic, "_extract_all_pages", extract)
    return b


async def _run(db, *urls, **fields):
    c = Company(name="Acme", active=True, scrape_urls=list(urls), **fields)
    db.add(c)
    db.commit()
    return await run_test(str(c.id), db=db)


@pytest.mark.asyncio
async def test_api_boards_need_no_browser_and_uber_goes_to_its_api(test_db, boards):
    boards.answers = {GH: ([_job(1)], []), UBER: ([_job(2, "uber")], [])}
    out = await _run(test_db, GH, UBER)
    assert boards.browsers == 0 and out["screenshots"] == []
    assert out["url_results"] == [
        {"url": GH, "ats": "Greenhouse API", "found": 1, "rejected": 0, "error": None},
        {"url": UBER, "ats": "Uber API", "found": 1, "rejected": 0, "error": None},
    ]
    assert out["urls_scraped"] == [f"{GH} (1 found via Greenhouse API)", f"{UBER} (1 found via Uber API)"]


@pytest.mark.asyncio
async def test_a_posting_on_two_addresses_counts_once(test_db, boards):
    boards.answers = {GH: ([_job(1), _job(2)], []), LEVER: ([_job(2), _job(3)], [])}
    out = await _run(test_db, GH, LEVER)
    assert [j["title"] for j in out["jobs"]] == [f"Program Manager {n}" for n in (1, 2, 3)]
    assert out["total_found"] == out["after_filter"] == 3
    assert [r["found"] for r in out["url_results"]] == [2, 2]


@pytest.mark.asyncio
async def test_one_failing_address_is_named_and_the_others_still_count(test_db, boards):
    boards.answers = {
        GH: ([], [{"title": "(none)", "url": GH, "selector": "greenhouse_api", "reason": "HTTP 404"}]),
        LEVER: ([_job(1)], [{"title": "Jobs", "url": "https://x.example", "selector": "lever_api", "reason": "Garbage"}]),
        PAGE: TimeoutError("Timeout 30000ms exceeded.\nCall log: navigating to https://u:p@careers/?token=abc"),
    }
    out = await _run(test_db, GH, LEVER, PAGE)
    assert boards.browsers == 1   # for the plain page only
    assert [(r["ats"], r["found"], r["rejected"], r["error"]) for r in out["url_results"]] == [
        ("Greenhouse API", 0, 0, "HTTP 404"),
        ("Lever API", 1, 1, None),
        ("Generic (Playwright)", 0, 0, "The site did not answer in time"),
    ]
    assert out["urls_scraped"][0] == f"{GH} (error: HTTP 404)"
    assert out["total_found"] == 1


@pytest.mark.asyncio
async def test_a_browser_that_does_not_start_fails_its_own_address_only(test_db, boards, monkeypatch):
    async def no_browser():
        raise RuntimeError("no memory")
    monkeypatch.setattr("backend.scraper._shared.browser._get_browser", no_browser)
    boards.answers = {GH: ([_job(1)], []), PAGE: ([], [])}
    out = await _run(test_db, PAGE, GH)
    assert [r["error"] for r in out["url_results"]] == ["no memory", None]
    assert out["total_found"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["file:///root/.linkedin_api/li_cookies.json", "http://169.254.169.254/",
                                 "http://runner-manager.example/", "http://127.0.0.1:8000/"])
async def test_an_address_saved_before_the_check_gives_no_screenshot(test_db, boards, monkeypatch, url):
    from backend.scraper._shared import url_safety
    monkeypatch.setattr(url_safety, "_lookup", lambda host: [(0, 0, 0, 0, ("172.18.0.5", 0))])
    boards.answers = {url: ([_job(1)], [])}
    out = await _run(test_db, url)
    assert out["screenshots"] == [] and boards.pages == [] and out["total_found"] == 0
    assert "not allowed" in out["url_results"][0]["error"]
    assert "172.18" not in str(out)   # what an internal name resolves to stays inside


@pytest.mark.asyncio
async def test_a_page_that_ends_inside_gives_no_screenshot(test_db, boards):
    boards.answers = {PAGE: ([_job(1)], []), "lands_on": "http://10.0.0.5/admin"}
    out = await _run(test_db, PAGE)
    assert out["screenshots"] == [] and boards.pages == [] and out["total_found"] == 0


@pytest.mark.asyncio
async def test_a_phenom_payload_is_not_part_of_the_display_line(test_db, boards):
    url = 'POST|https://user:pw@careers.acme.example/widgets|{"selected_fields": {"category": ["X"]}}'
    boards.answers = {url: ([_job(1)], [])}
    out = await _run(test_db, url)
    assert out["urls_scraped"] == ["https://careers.acme.example/widgets (1 found via Phenom API)"]


# ── The run ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_the_run_refuses_an_internal_page_and_reads_the_rest(boards, monkeypatch):
    from types import SimpleNamespace
    from backend.scraper.sources import company_pages as cp

    opened = []

    class _Page:
        async def goto(self, url, **kw):
            opened.append(url)

    async def new_page(_browser):
        return _Page()

    async def nothing(*a, **k):
        return None

    async def greenhouse(url, debug=False, **kw):
        return [_job(1)]
    monkeypatch.setattr(cp, "_new_page", new_page)
    monkeypatch.setattr(cp, "_close_page", nothing)
    monkeypatch.setattr(cp.greenhouse, "scrape", greenhouse)
    jobs, errors = await cp._fetch_postings(SimpleNamespace(max_pages=1, wait_for_selector=None),
                                            ["file:///etc/passwd", "http://10.0.0.5/", GH], None)
    assert opened == []
    assert [j["url"] for j in jobs] == [_job(1)["url"]] and len(errors) == 2


# ── Saving ───────────────────────────────────────────────────────────────────

BAD = ["http://169.254.169.254/latest", "file:///etc/passwd", "http://runner-manager:8000/", "javascript:alert(1)",
       "careers.acme.com", "POST|http://10.0.0.1/x|{}", "POST|https://careers.acme.com/widgets|{broken"]


@pytest.fixture
def client(api_client, test_db, monkeypatch):
    async def no_lookup(company_id):
        return None
    monkeypatch.setattr("backend.api.routes_companies._fire_h1b_async", no_lookup)
    test_db.add(Setting(key="dashboard_api_key", value=""))
    test_db.commit()
    return api_client


@pytest.mark.parametrize("url", BAD)
def test_create_refuses_an_address_that_is_not_a_public_site(client, test_db, url):
    r = client.post("/api/companies", json={"name": "Acme", "scrape_urls": [GH, url]})
    assert r.status_code == 422 and r.json()["detail"] == "invalid_scrape_url"
    assert url[:40] in r.json()["message"]
    assert test_db.query(Company).count() == 0


def test_create_accepts_company_domains_and_phenom_entries(client):
    urls = [GH, "https://careers.acme.com/search-jobs/results?x=1", 'POST|https://careers.acme.com/widgets|{"a": 1}']
    r = client.post("/api/companies", json={"name": "Acme", "scrape_urls": [*urls, "  "]})
    assert r.status_code == 200 and r.json()["scrape_urls"] == urls


def test_patch_checks_changed_addresses_only_and_writes_nothing_on_refusal(client, test_db):
    old = "http://intranet/jobs"   # saved before the check existed
    c = Company(name="Acme", scrape_urls=[old], tier=2)
    test_db.add(c)
    test_db.commit()
    path = f"/api/companies/{c.id}"

    assert client.patch(path, json={"tier": 1}).json()["tier"] == 1
    r = client.patch(path, json={"tier": 3, "scrape_urls": [old, GH]})
    assert r.status_code == 200 and r.json()["scrape_urls"] == [old, GH]
    for bad in BAD:
        r = client.patch(path, json={"tier": 5, "scrape_urls": [old, bad]})
        assert r.status_code == 422 and r.json()["detail"] == "invalid_scrape_url"
    assert client.patch(path, json={"scrape_urls": "https://x.com"}).status_code == 422
    assert client.patch(path, json={"scrape_urls": [1]}).status_code == 422
    test_db.expire_all()
    assert (c.tier, c.scrape_urls) == (3, [old, GH])
    assert client.patch(path, json={"scrape_urls": []}).json()["scrape_urls"] == []


def test_a_login_in_an_address_is_not_echoed(client):
    r = client.post("/api/companies", json={"name": "Acme", "scrape_urls": ["http://user:hunter2@10.0.0.1/"]})
    assert r.status_code == 422 and "hunter2" not in r.text


# ── Words for errors ─────────────────────────────────────────────────────────

def test_error_text_loses_logins_and_query_strings():
    text = clean_error_text("Page.goto failed at https://u:p@x.example/a?token=abc&q=secret role \nCall log:\n more")
    assert text == "Page.goto failed at https://x.example/a role"
    assert len(clean_error_text("x" * 900)) == 200
    assert clean_error_text(None) == ""


@pytest.mark.parametrize("error,words", [
    (ValueError("Page.goto: net::ERR_CONNECTION_REFUSED at http://x/"), "refused the connection"),
    (ValueError("Page.goto: net::ERR_SSL_PROTOCOL_ERROR at http://x/"), "ERR_SSL_PROTOCOL_ERROR"),
    (RuntimeError("Uber jobs API answered 429 (rate limited)"), "answered 429"),
    (KeyError("jobs"), "KeyError"),
])
def test_readable_fetch_error(error, words):
    assert words in readable_fetch_error(error)


def test_readable_json_and_network_errors():
    import httpx
    import json
    with pytest.raises(json.JSONDecodeError) as e:
        json.loads("<html>")
    assert "expected JSON" in readable_fetch_error(e.value)
    assert "Could not connect" in readable_fetch_error(httpx.ConnectError("x"))
    assert "in time" in readable_fetch_error(httpx.ReadTimeout("x"))
