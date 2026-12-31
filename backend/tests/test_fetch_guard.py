"""Addresses a user or a posting supplies: what may be saved, what may be fetched, and where the
ATS handlers may be led. No DNS and no network: names answer from a table (conftest's `_no_dns`
or a test's own) and httpx's transport is replaced."""
import gzip
import json
from urllib.parse import urlsplit

import httpx
import pytest

from backend.scraper._shared import url_safety as us
from backend.scraper._shared.url_safety import (
    ResponseTooLargeError, UnsafeURLError, check_fetch_url_syntax, check_search_url_syntax, public_client,
    resolve_public_http_url, safe_get, without_credentials,
)
from backend.scraper.ats import google, lever, oracle_hcm, phenom, talentbrew
from backend.scraper.sources import levelsfyi


# ── What may be saved ────────────────────────────────────────────────────────

@pytest.mark.parametrize("url", [
    "https://boards.greenhouse.io/acme", "http://careers.acme.com:8443/jobs?q=a b#/list",
    "https://acme.wd5.myworkdayjobs.com/en-US/Site", "HTTPS://Careers.Acme.com/", "https://8.8.8.8/jobs",
    "https://müller.example/karriere", "  https://careers.acme.com/jobs  ",
    'POST|https://careers.acme.com/widgets|{"ddoKey":\n "refineSearch"}', "POST|https://careers.acme.com/widgets",
])
def test_public_addresses_are_accepted_without_dns(url, monkeypatch):
    monkeypatch.setattr(us, "_lookup", lambda host: pytest.fail("looked a name up"))
    check_fetch_url_syntax(url)


@pytest.mark.parametrize("url", [
    "", "careers.acme.com/jobs", "file:///etc/passwd", "javascript:alert(1)", "ftp://acme.com/", "data:text/html,x",
    "http://", "http://localhost/", "http://localhost:8000/", "http://api.localhost/", "http://runner-manager:8000/",
    "http://db/", "http://printer.local/", "http://metadata.google.internal/", "http://nas.lan/", "http://nas.lan./",
    "http://127.0.0.1/", "http://2130706433/", "http://0x7f.1/", "http://017700000001/", "http://10.1.2.3/",
    "http://192.168.0.1/", "http://169.254.169.254/latest/", "http://100.64.0.1/", "http://[::1]/",
    "http://[::ffff:10.0.0.1]/", "http://0.0.0.0/", "http://acme.com:port/", "http://[broken/",
    "http://10.0.0.1\\@acme.com/", "http://ac me.com/",
    "POST|http://runner-manager:8000/v1|{}", "POST|file:///etc/passwd|{}", "POST|https://acme.com/w|{not json",
    "POST|https://acme.com/w|[1]",
])
def test_everything_else_is_refused(url):
    with pytest.raises(UnsafeURLError):
        check_fetch_url_syntax(url)


@pytest.mark.parametrize("url,ok", [
    (None, True), ("", True), ("www.levels.fyi/jobs?x=1", True), ("https://hiring.cafe/?q=a", True),
    ("file:///etc/passwd", False), ("10.0.0.1/jobs?levels.fyi", False), ("http://10.0.0.1/jobs", False),
])
def test_a_search_address_may_be_empty_or_lack_its_scheme(url, ok):
    if ok:
        check_search_url_syntax(url)
    else:
        with pytest.raises(UnsafeURLError):
            check_search_url_syntax(url)


def test_a_backslash_cannot_hide_the_real_host():
    """urlsplit reads example.com here, a browser 10.0.0.1."""
    with pytest.raises(UnsafeURLError):
        resolve_public_http_url("http://10.0.0.1\\@example.com/")


def test_without_credentials():
    assert without_credentials("https://u:p@x.com/a?b=c@d") == "https://x.com/a?b=c@d"
    assert without_credentials("https://x.com/a@b") == "https://x.com/a@b"


# ── Which handler a URL gets ─────────────────────────────────────────────────

@pytest.mark.parametrize("is_handler,url", [
    (google.is_google, "http://10.0.0.1/?x=google.com/about/careers"),
    (google.is_google, "http://evilgoogle.com/about/careers"),
    (lever.is_lever, "http://10.0.0.1/?x=jobs.lever.co/acme"),
    (oracle_hcm.is_oracle_hcm, "http://10.0.0.1/?x=oraclecloud.com/hcmUI/CandidateExperience"),
    (oracle_hcm.is_oracle_hcm, "http://evil.com/oraclecloud.com/hcmUI/CandidateExperience"),
    (talentbrew.is_talentbrew, "http://10.0.0.1/?x=/search-jobs/results?"),
    (levelsfyi._is_levelsfyi, "http://10.0.0.1/jobs?levels.fyi"),
    (levelsfyi._is_levelsfyi, "http://levels.fyi.evil.com/jobs"),
])
def test_a_vendor_name_elsewhere_in_the_url_does_not_count(is_handler, url):
    assert not is_handler(url)


@pytest.mark.parametrize("is_handler,url", [
    (google.is_google, "https://www.google.com/about/careers/applications/jobs/results?q=x"),
    (lever.is_lever, "https://jobs.lever.co/acme?team=X"),
    (oracle_hcm.is_oracle_hcm, "https://eeho.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs"),
    (oracle_hcm.is_oracle_hcm, "https://careers.oracle.com/en/sites/jobsearch/jobs?keyword=x"),
    (talentbrew.is_talentbrew, "https://careers.blackrock.com/search-jobs/results?ActiveFacetID=0"),   # a company's own host
    (levelsfyi._is_levelsfyi, "https://www.levels.fyi/jobs/location/canada?searchText=x"),
])
def test_the_real_addresses_still_match(is_handler, url):
    assert is_handler(url)


@pytest.mark.asyncio
async def test_the_levels_test_path_checks_its_host_before_a_browser_starts(monkeypatch):
    async def no_browser():
        pytest.fail("a browser was started")
    monkeypatch.setattr(levelsfyi, "_get_browser", no_browser)
    with pytest.raises(levelsfyi.LevelsFyiPageError, match="not a levels.fyi"):
        await levelsfyi._scrape_levelsfyi("http://10.0.0.1/jobs?levels.fyi")


# ── public_client ────────────────────────────────────────────────────────────

@pytest.fixture
def web(monkeypatch):
    """`web.pages[(host, path)] = httpx.Response`; `web.sent` is what reached the network layer."""
    class _Web:
        dns = {"careers.example": "93.184.216.34", "b.example": "93.184.216.35",
               "inner.example": "10.0.0.5", "mixed.example": None}
        pages, sent, proxies = {}, [], []

    w = _Web()
    w.pages, w.sent, w.proxies = {}, [], []

    def lookup(host):
        ips = ["93.184.216.34", "10.0.0.5"] if host == "mixed.example" else [w.dns[host]]
        return [(0, 0, 0, 0, (ip, 0)) for ip in ips]

    def handler(request):
        w.sent.append(request)
        return w.pages[(request.headers["host"], request.url.path)]

    def transport(proxy=None):
        w.proxies.append(proxy)
        return httpx.MockTransport(handler)

    monkeypatch.setattr(us, "_lookup", lookup)
    monkeypatch.setattr(us, "getproxies", lambda: {})
    monkeypatch.setattr(httpx, "AsyncHTTPTransport", transport)
    return w


@pytest.mark.asyncio
async def test_a_request_goes_to_the_checked_address_under_the_sites_name(web):
    web.pages[("careers.example", "/api")] = httpx.Response(200, text="ok")
    async with public_client() as client:
        resp = await client.post("https://careers.example/api?a=1", json={"x": 1})
    assert resp.text == "ok" and str(resp.url) == "https://careers.example/api?a=1"
    sent = web.sent[0]
    assert str(sent.url) == "https://93.184.216.34/api?a=1"
    assert sent.extensions["sni_hostname"] == "careers.example"   # TLS still names the site


@pytest.mark.asyncio
@pytest.mark.parametrize("location", [
    "http://169.254.169.254/latest/meta-data/", "http://inner.example/", "http://mixed.example/", "//127.0.0.1:8000/x",
])
async def test_a_redirect_inside_is_not_followed(web, location):
    web.pages[("careers.example", "/api")] = httpx.Response(302, headers={"location": location})
    async with public_client() as client:
        for send in (client.get, client.post):
            with pytest.raises(UnsafeURLError):
                await send("https://careers.example/api")
    assert {r.headers["host"] for r in web.sent} == {"careers.example"}


@pytest.mark.asyncio
async def test_a_public_redirect_is_followed_with_its_own_connection_pool(web):
    web.pages[("careers.example", "/a")] = httpx.Response(301, headers={"location": "https://b.example/b"})
    web.pages[("b.example", "/b")] = httpx.Response(200, text="there")
    async with public_client() as client:
        assert (await client.get("https://careers.example/a")).text == "there"
    assert len(web.proxies) == 2


@pytest.mark.asyncio
async def test_a_name_is_looked_up_once_a_client(web, monkeypatch):
    """A record that changes between two pages of one board is not followed inside."""
    answers = iter(["93.184.216.34"])
    monkeypatch.setattr(us, "_lookup", lambda host: [(0, 0, 0, 0, (next(answers, "10.0.0.5"), 0))])
    web.pages[("careers.example", "/api")] = httpx.Response(200)
    async with public_client() as client:
        await client.get("https://careers.example/api")
        await client.get("https://careers.example/api")
    assert {r.url.host for r in web.sent} == {"93.184.216.34"}


@pytest.mark.asyncio
async def test_the_next_address_is_tried(web, monkeypatch):
    monkeypatch.setattr(us, "_lookup", lambda host: [(0, 0, 0, 0, (ip, 0)) for ip in ("2606:4700::1", "93.184.216.34")])
    tried = []

    def handler(request):
        tried.append(request.url.host)
        if len(tried) == 1:
            raise httpx.ConnectError("no route")
        return httpx.Response(200)

    monkeypatch.setattr(httpx, "AsyncHTTPTransport", lambda proxy=None: httpx.MockTransport(handler))
    async with public_client() as client:
        assert (await client.get("https://careers.example/")).status_code == 200
    assert tried == ["93.184.216.34", "2606:4700::1"]


@pytest.mark.asyncio
async def test_an_operators_proxy_is_used_by_name_and_the_check_still_runs(web, monkeypatch):
    monkeypatch.setattr(us, "getproxies", lambda: {"https": "http://proxy.corp:3128", "http": "http://proxy.corp:3128"})
    monkeypatch.setattr(us, "proxy_bypass", lambda host: False)
    web.pages[("careers.example", "/")] = httpx.Response(200)
    async with public_client() as client:
        await client.get("https://careers.example/")
        with pytest.raises(UnsafeURLError):
            await client.get("http://inner.example/")
    assert web.proxies == ["http://proxy.corp:3128"]
    assert web.sent[0].url.host == "careers.example"


# ── Size cap ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_body_is_read_up_to_the_cap_counting_what_it_unpacks_to(web):
    async def endless():
        while True:
            yield b"x" * 65536

    bomb = gzip.compress(b"0" * 3_000_000)
    assert len(bomb) < 10_000
    web.pages[("careers.example", "/endless")] = httpx.Response(200, content=endless())
    web.pages[("careers.example", "/bomb")] = httpx.Response(200, headers={"content-encoding": "gzip"},
                                                             stream=httpx.ByteStream(bomb))
    web.pages[("careers.example", "/fine")] = httpx.Response(200, json={"a": 1})
    async with public_client(max_bytes=1024 * 1024) as client:
        for path in ("endless", "bomb"):
            with pytest.raises(ResponseTooLargeError):
                await client.get(f"https://careers.example/{path}")
        assert (await client.get("https://careers.example/fine")).json() == {"a": 1}


@pytest.mark.asyncio
async def test_safe_get_has_the_cap_too(web, monkeypatch):
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, text="x" * 2000)), **kw))
    assert len((await safe_get("https://careers.example/")).text) == 2000
    with pytest.raises(ResponseTooLargeError):
        await safe_get("https://careers.example/", max_bytes=1000)


# ── The handlers that take any company's host ────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("scrape,url", [
    (phenom.scrape, 'POST|http://inner.example/run|{"cmd": 1}'),
    (phenom.scrape, 'POST|http://127.0.0.1:8000/run|{}'),
    (talentbrew.scrape, "http://inner.example/search-jobs/results?x=1"),
])
async def test_an_internal_host_gets_no_request(web, scrape, url):
    with pytest.raises(UnsafeURLError):
        await scrape(url)
    assert web.sent == []


@pytest.mark.asyncio
async def test_a_companys_own_career_domain_keeps_working(web):
    web.pages[("careers.example", "/widgets")] = httpx.Response(200, json={"refineSearch": {
        "totalHits": 1, "data": {"jobs": [{"title": "Program Manager", "jobId": "7", "city": "Austin"}]}}})
    jobs = await phenom.scrape('POST|https://careers.example/widgets|{"ddoKey": "refineSearch"}')
    assert [j["url"] for j in jobs] == ["https://careers.example/global/en/job/7"]
    assert json.loads(web.sent[0].content)["size"] == 200

    web.pages[("careers.example", "/search-jobs/results")] = httpx.Response(200, json={
        "results": '<a href="/job/austin/program-manager/1/2"><h2>Program Manager</h2></a>'})
    jobs = await talentbrew.scrape("https://careers.example/search-jobs/results?x=1")
    assert [urlsplit(j["url"]).path for j in jobs] == ["/job/austin/program-manager/1/2"]


@pytest.mark.asyncio
@pytest.mark.parametrize("scrape,url,path", [
    (phenom.scrape, "POST|https://careers.example/widgets|{}", "/widgets"),
    (talentbrew.scrape, "https://careers.example/search-jobs/results?x=1", "/search-jobs/results"),
])
async def test_an_error_status_is_named(web, scrape, url, path):
    web.pages[("careers.example", path)] = httpx.Response(503, text="<html>down</html>")
    with pytest.raises(RuntimeError, match="HTTP 503"):
        await scrape(url)


@pytest.mark.asyncio
async def test_a_description_is_not_read_through_a_redirect_inside(web, monkeypatch):
    from backend.scraper.ats._descriptions import _fetch_job_description

    async def page_refused(url, **kw):   # the plain page read after the API (test_url_safety.py)
        raise UnsafeURLError("redirect")
    monkeypatch.setattr(us, "safe_get", page_refused)
    web.dns = {**web.dns, "acme.eightfold.ai": "93.184.216.36"}
    web.pages[("acme.eightfold.ai", "/api/apply/v2/jobs/5")] = httpx.Response(
        302, headers={"location": "http://inner.example/"})
    assert await _fetch_job_description("https://acme.eightfold.ai/careers/job/5") is None
    assert {r.headers["host"] for r in web.sent} == {"acme.eightfold.ai"}
