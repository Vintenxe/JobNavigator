"""The clients of the job boards and of the sites that refuse Python's TLS fingerprint: every
redirect hop is checked and a body is read up to a cap. Nothing leaves the machine: httpx's
network layer is replaced, and curl talks to a small server on 127.0.0.1 that plays every host."""
import asyncio
import gzip
import json
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
import pytest
import pytest_asyncio

from backend.scraper._shared import job_boards
from backend.scraper._shared import url_safety as us
from backend.scraper._shared.curl_session import PublicSession, public_session
from backend.scraper._shared.url_safety import ResponseTooLargeError, UnsafeURLError
from backend.scraper.sources import caribbeanjobs, eluta, freehire, jobright, trulyremote

DNS = {"inner.example": "10.0.0.5"}   # every other name is public
INSIDE = ["http://10.0.0.5/admin", "http://inner.example/admin", "http://169.254.169.254/latest/", "//10.0.0.5:8000/x"]


@pytest.fixture
def net(monkeypatch):
    """`net.pages[(host, path)] = httpx.Response`; `net.sent` is what reached the network layer."""
    w = SimpleNamespace(pages={}, sent=[])

    async def handle(self, request):
        w.sent.append(request)
        return w.pages[(request.headers["host"], request.url.path)]
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
    monkeypatch.setattr(us, "_lookup", lambda host: [(0, 0, 0, 0, (DNS.get(host, "93.184.216.34"), 0))])
    monkeypatch.setattr(us, "getproxies", lambda: {})
    return w


def _hosts(net):
    return {r.headers["host"] for r in net.sent}


async def _endless():
    while True:
        yield b"x" * 65536


# ── The boards' shared client ────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("location", INSIDE)
async def test_a_board_cannot_lead_its_client_inside(net, location):
    net.pages[("board.example", "/job")] = httpx.Response(302, headers={"location": location})
    async with job_boards.http_client() as client:
        with pytest.raises(UnsafeURLError):
            await client.get("https://board.example/job")
        with pytest.raises(UnsafeURLError):      # a job link of a feed that starts inside
            await client.get(location if location.startswith("http") else "http:" + location)
    assert _hosts(net) == {"board.example"}


@pytest.mark.asyncio
async def test_a_board_is_still_followed_to_another_public_host_with_the_same_headers(net):
    net.pages[("board.example", "/job")] = httpx.Response(301, headers={"location": "https://www.board.example/job/1"})
    net.pages[("www.board.example", "/job/1")] = httpx.Response(200, text="the job")
    async with job_boards.http_client() as client:
        assert (await client.get("https://board.example/job")).text == "the job"
    assert {r.headers["user-agent"] for r in net.sent} == {job_boards.UA}
    assert {r.headers["accept-language"] for r in net.sent} == {"en-US,en;q=0.9"}


@pytest.mark.asyncio
async def test_elutas_own_transport_covers_eluta_only(net):
    """It is not the checked transport, so a redirect away from Eluta must leave it."""
    net.pages[("www.eluta.ca", "/job")] = httpx.Response(302, headers={"location": "http://inner.example/admin"})
    async with job_boards.http_client(eluta._mounts()) as client:
        with pytest.raises(UnsafeURLError):
            await client.get("https://www.eluta.ca/job")
    assert _hosts(net) == {"www.eluta.ca"}


@pytest.mark.asyncio
async def test_an_endless_board_page_is_one_boards_error(net, monkeypatch):
    real = us.public_client
    monkeypatch.setattr(job_boards, "public_client", lambda **kw: real(max_bytes=100_000, **kw))
    net.pages[("board.example", "/feed")] = httpx.Response(200, content=_endless())

    async def listing(client, search, limit):
        await client.get("https://board.example/feed?q=secretterm")
    async with job_boards.http_client() as client:
        rows, breakdown = await job_boards._collect(client, SimpleNamespace(name="S"),
                                                    {"b": job_boards.Board("B", listing)}, 10)
    assert rows == [] and breakdown["b"]["error"].startswith("ResponseTooLargeError")


# ── The sources with a client of their own ───────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("module", [caribbeanjobs, trulyremote, jobright])
async def test_an_own_client_stays_on_its_host(net, module):
    net.pages[("board.example", "/")] = httpx.Response(302, headers={"location": "https://other.example/"})
    async with module._client() as client:
        assert (await client.get("https://board.example/")).status_code == 302
        assert client.timeout == httpx.Timeout(30)
    assert _hosts(net) == {"board.example"}


@pytest.mark.asyncio
@pytest.mark.parametrize("module,name", [(caribbeanjobs, "public_client"), (trulyremote, "public_client"),
                                         (jobright, "size_cap")])
async def test_an_own_client_stops_reading_at_the_cap(net, monkeypatch, module, name):
    real = getattr(us, name)
    monkeypatch.setattr(module, name, lambda **kw: real(max_bytes=100_000, **kw))
    net.pages[("board.example", "/")] = httpx.Response(200, content=_endless())
    async with module._client() as client:
        with pytest.raises(ResponseTooLargeError):
            await client.get("https://board.example/")


@pytest.mark.asyncio
async def test_a_roster_link_that_points_inside_is_not_requested(net):
    jobs = [{"url": u} for u in ("http://inner.example/admin", "http://127.0.0.1:8000/api/settings", "file:///etc/passwd")]
    async with trulyremote._client() as client:
        assert await trulyremote._fetch_details(client, jobs) == {}
    assert net.sent == []


@pytest.mark.asyncio
async def test_freehire_asks_its_api_only_and_reads_up_to_the_cap(net, monkeypatch):
    search = SimpleNamespace(direct_url="", search_term="x", results_wanted=5)
    net.pages[("freehire.me", "/api/v1/jobs/search")] = httpx.Response(302, headers={"location": "http://inner.example/"})
    with pytest.raises(httpx.HTTPStatusError):
        await freehire._fetch_all(search)
    assert _hosts(net) == {"freehire.me"}
    monkeypatch.setattr(freehire, "size_cap", lambda: us.size_cap(100_000))
    net.pages[("freehire.me", "/api/v1/jobs/search")] = httpx.Response(200, content=_endless())
    with pytest.raises(ResponseTooLargeError):
        await freehire._fetch_all(search)


# ── curl_cffi: Workday, hiring.cafe, Remote Rocketship ───────────────────────

@pytest_asyncio.fixture
async def curl_site(monkeypatch):
    """`site.pages[path] = (status, headers, body)`; `site.seen` holds (method, host, path, body).
    The names below have no real DNS entry: a request that arrives used the checked address."""
    s = SimpleNamespace(pages={}, seen=[], headers=[], looked_up=[])

    async def serve(reader, writer):
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode()
            first, *lines = head.strip().split("\r\n")
            headers = {k.lower(): v.strip() for k, _, v in (ln.partition(":") for ln in lines)}
            body = await reader.readexactly(int(headers.get("content-length", 0)))
            method, path, _ = first.split(" ")
            s.seen.append((method, headers["host"].split(":")[0], path, body.decode()))
            s.headers.append(headers)
            status, extra, answer = s.pages[path.split("?")[0]]
            length = [] if answer == "endless" else [f"Content-Length: {len(answer)}"]
            writer.write("\r\n".join([f"HTTP/1.1 {status} X", "Connection: close", *length,
                                      *(f"{k}: {v}" for k, v in extra.items()), "", ""]).encode())
            while answer == "endless":
                writer.write(b"x" * 65536)
                await writer.drain()
            writer.write(answer)
            await writer.drain()
        except (OSError, EOFError):
            pass
        finally:
            writer.close()

    def lookup(host):
        s.looked_up.append(host)
        return [(0, 0, 0, 0, ("10.0.0.5" if host == "inner.example" else "127.0.0.1", 0))]

    for name in ("http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setattr(us, "_lookup", lookup)
    monkeypatch.setattr(us, "_is_public_ip", lambda ip: ip == "127.0.0.1")   # this test's "internet"
    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    s.port = server.sockets[0].getsockname()[1]
    s.url = f"http://board.example:{s.port}"
    yield s
    server.close()


@pytest.mark.asyncio
async def test_curl_connects_to_the_checked_address_as_a_browser(curl_site):
    curl_site.pages["/jobs"] = (200, {"Content-Type": "application/json"}, '{"a": "é"}'.encode())
    async with public_session(5) as session:
        resp = await session.post(f"{curl_site.url}/jobs", json={"x": 1}, headers={"Accept": "application/json"})
        await session.get(f"{curl_site.url}/jobs", params={"id": "7"})
    assert resp.status_code == 200 and resp.json() == {"a": "é"} and resp.text == '{"a": "é"}'
    assert str(resp.url) == f"{curl_site.url}/jobs"
    assert [r[:3] for r in curl_site.seen] == [("POST", "board.example", "/jobs"), ("GET", "board.example", "/jobs?id=7")]
    assert json.loads(curl_site.seen[0][3]) == {"x": 1}
    assert "Chrome/" in curl_site.headers[0]["user-agent"]
    assert curl_site.looked_up == ["board.example"]       # once a session: a changed record is not followed


@pytest.mark.asyncio
@pytest.mark.parametrize("location", [*INSIDE, "file:///etc/passwd"])
@pytest.mark.parametrize("method", ["get", "post"])
async def test_curl_is_not_led_inside(curl_site, location, method):
    curl_site.pages["/jobs"] = (302, {"Location": location}, b"")
    async with public_session(5) as session:
        with pytest.raises(UnsafeURLError):
            await getattr(session, method)(f"{curl_site.url}/jobs")
    assert [r[2] for r in curl_site.seen] == ["/jobs"]


@pytest.mark.asyncio
async def test_curl_follows_a_public_redirect_the_way_browsers_do(curl_site):
    curl_site.pages.update({
        "/moved": (302, {"Location": f"http://www.board.example:{curl_site.port}/there?b=2"}, b""),
        "/kept": (307, {"Location": "/there"}, b""), "/there": (200, {}, b"there")})
    async with public_session(5) as session:
        resp = await session.post(f"{curl_site.url}/moved", params={"a": "1"}, json={"x": 1})
        assert resp.text == "there" and urlsplit(str(resp.url)).hostname == "www.board.example"
        await session.post(f"{curl_site.url}/kept", json={"x": 1})
    assert [r[:3] for r in curl_site.seen] == [
        ("POST", "board.example", "/moved?a=1"), ("GET", "www.board.example", "/there?b=2"),
        ("POST", "board.example", "/kept"), ("POST", "board.example", "/there")]
    assert curl_site.seen[1][3] == "" and json.loads(curl_site.seen[3][3]) == {"x": 1}


@pytest.mark.asyncio
async def test_curl_gives_a_redirect_loop_up(curl_site):
    curl_site.pages["/loop"] = (302, {"Location": "/loop"}, b"")
    async with public_session(5) as session:
        with pytest.raises(UnsafeURLError, match="Too many redirects"):
            await session.get(f"{curl_site.url}/loop")
    assert len(curl_site.seen) == us.MAX_CLIENT_REDIRECTS + 1


@pytest.mark.asyncio
async def test_curl_reads_up_to_the_cap_counting_what_a_body_unpacks_to(curl_site):
    curl_site.pages.update({"/endless": (200, {}, "endless"), "/fine": (200, {}, b"y" * 90_000),
                            "/bomb": (200, {"Content-Encoding": "gzip"}, gzip.compress(b"0" * 3_000_000))})
    async with PublicSession(max_bytes=100_000, impersonate="chrome", timeout=5) as session:
        for path in ("/endless", "/bomb"):
            with pytest.raises(ResponseTooLargeError):
                await session.get(curl_site.url + path)
        assert len((await session.get(f"{curl_site.url}/fine")).content) == 90_000


@pytest.mark.asyncio
async def test_curl_uses_an_operators_proxy_by_name_and_the_check_still_runs(curl_site, monkeypatch):
    monkeypatch.setenv("http_proxy", f"http://127.0.0.1:{curl_site.port}")
    curl_site.pages["http://board.example/jobs"] = (200, {}, b"through the proxy")
    async with public_session(5) as session:
        assert (await session.get("http://board.example/jobs")).text == "through the proxy"
        with pytest.raises(UnsafeURLError):
            await session.get("http://inner.example/admin")
    assert len(curl_site.seen) == 1


@pytest.mark.real_workday_client
def test_the_three_sites_that_need_curl_use_the_checked_session():
    from backend.scraper.ats import workday
    from backend.scraper.sources import hiring_cafe, remote_rocketship
    for session, timeout in ((workday._client(12), 12), (hiring_cafe._session(), 40), (remote_rocketship._session(), 40)):
        assert isinstance(session, PublicSession)
        assert (session.impersonate, session.timeout, session.allow_redirects) == ("chrome", timeout, False)


@pytest.mark.asyncio
async def test_an_h1b_lookup_follows_no_redirect_inside(monkeypatch):
    from backend.analyzer import h1b_checker as h
    from backend.scraper._shared import url_safety
    made = []
    real = url_safety.public_client
    monkeypatch.setattr(url_safety, "public_client", lambda *a, **k: made.append(1) or real(*a, **k))

    async def refuse(self, request):
        raise url_safety.UnsafeURLError("inside")
    monkeypatch.setattr(url_safety._PublicTransport, "handle_async_request", refuse)
    with pytest.raises(url_safety.UnsafeURLError):
        await h._fetch_h1bdata("Acme")
    assert made


@pytest.mark.asyncio
async def test_a_name_only_the_operators_proxy_can_look_up_is_left_to_it(monkeypatch):
    from backend.scraper._shared import url_safety as u

    def no_dns(host):
        raise OSError("Name or service not known")
    monkeypatch.setattr(u, "_lookup", no_dns)
    assert await u.resolve_unless_proxied("https://board.example.com/x", "http://proxy:3128") is None
    with pytest.raises(u.UnsafeURLError):
        await u.resolve_unless_proxied("https://board.example.com/x", None)
    for inside in ("http://10.0.0.5/", "http://127.0.0.1:8000/", "http://localhost/", "http://db.internal/"):
        with pytest.raises(u.UnsafeURLError):
            await u.resolve_unless_proxied(inside, "http://proxy:3128")
    monkeypatch.setattr(u, "_lookup", lambda host: [(2, 1, 6, "", ("10.0.0.5", 0))])
    with pytest.raises(u.UnsafeURLError):
        await u.resolve_unless_proxied("https://looks-public.example.com/", "http://proxy:3128")
