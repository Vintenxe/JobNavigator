"""The scraping browser's way out (scraper/_shared/egress.py) and `guarded_goto`.

A small site on 127.0.0.1 plays every host: DNS answers come from a table, and the proxy's one
dial is redirected to that site, so nothing leaves the machine. The Chromium tests need a browser
(JN_TEST_CHROMIUM names one that is not Playwright's own) and skip without."""
import asyncio
import os
import types

import pytest
import pytest_asyncio

from backend.scraper._shared import browser, egress, url_safety
from backend.scraper._shared.url_safety import UnsafeURLError

INTERNAL = "SECRET-INTERNAL-PAGE"


class _Site:
    """One HTTP/1.1 server for every host name; remembers (host, path) and the address dialled."""

    def __init__(self):
        self.seen, self.dialled = [], []
        self.dns = {"public.example": "93.184.216.34", "other.example": "93.184.216.35",
                    "inner.example": "10.0.0.5", "metadata.example": "169.254.169.254"}
        self.pages = {}

    async def handle(self, reader, writer):
        try:
            while True:   # keep-alive on purpose: the proxy must not depend on the site closing
                head = (await reader.readuntil(b"\r\n\r\n")).decode()
                lines = head.split("\r\n")
                headers = dict(ln.lower().split(": ", 1) for ln in lines[1:] if ": " in ln)
                body = await reader.readexactly(int(headers.get("content-length", 0)))
                method, path, _ = lines[0].split(" ")
                self.seen.append((method, headers.get("host"), path, body.decode()))
                status, extra, text = self.pages.get((headers["host"], path), (404, "", "not found"))
                writer.write(f"HTTP/1.1 {status} X\r\nContent-Type: text/html\r\n{extra}"
                             f"Content-Length: {len(text)}\r\n\r\n{text}".encode())
                await writer.drain()
                if headers.get("connection") == "close":
                    return
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    def lookup(self, host):
        if host not in self.dns:
            raise OSError("unknown name")
        return [(None, None, None, None, (self.dns[host], 0))]


@pytest_asyncio.fixture
async def site(monkeypatch):
    s = _Site()
    server = await asyncio.start_server(s.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    real = asyncio.open_connection

    async def dial(ip, to_port):
        s.dialled.append((ip, to_port))
        return await real("127.0.0.1", port)

    monkeypatch.setattr(egress, "_dial", dial)
    monkeypatch.setattr(url_safety, "_lookup", s.lookup)
    monkeypatch.setattr(egress, "getproxies", lambda: {})
    monkeypatch.setattr(url_safety, "getproxies", lambda: {})
    yield s
    server.close()


async def _proxy(raw: bytes) -> bytes:
    options = await egress.launch_options()
    port = int(options["proxy"]["server"].rsplit(":", 1)[1])
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(raw)
    await writer.drain()
    out = await asyncio.wait_for(reader.read(), 10)
    writer.close()
    return out


# ── The proxy ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("target", [
    "inner.example:443", "metadata.example:80", "127.0.0.1:8000", "[::1]:443", "2130706433:80",
    "169.254.169.254:80", "[::ffff:10.0.0.1]:443",
])
async def test_a_tunnel_to_a_private_address_is_refused_before_any_connection(site, target):
    assert (await _proxy(f"CONNECT {target} HTTP/1.1\r\n\r\n".encode())).startswith(b"HTTP/1.1 403")
    assert site.dialled == []


@pytest.mark.asyncio
async def test_a_tunnel_reaches_the_address_that_was_checked(site):
    site.pages[("public.example", "/x")] = (200, "", "hello")
    out = await _proxy(b"CONNECT public.example:443 HTTP/1.1\r\nHost: public.example:443\r\n\r\n"
                       b"GET /x HTTP/1.1\r\nhost: public.example\r\nconnection: close\r\n\r\n")
    assert out.startswith(b"HTTP/1.1 200 Connection established") and out.endswith(b"hello")
    assert site.dialled == [("93.184.216.34", 443)]   # the IP, not the name: nothing resolves again


@pytest.mark.asyncio
async def test_plain_http_is_forwarded_as_the_site_expects_it(site):
    site.pages[("public.example", "/search?q=1")] = (200, "", "ok")
    out = await _proxy(b"POST http://public.example/search?q=1 HTTP/1.1\r\nHost: public.example\r\n"
                       b"Proxy-Connection: keep-alive\r\nProxy-Authorization: x\r\nContent-Length: 3\r\n\r\nabc")
    assert out.endswith(b"ok")
    assert site.seen == [("POST", "public.example", "/search?q=1", "abc")]
    assert site.dialled == [("93.184.216.34", 80)]


@pytest.mark.asyncio
async def test_a_second_request_cannot_ride_on_the_first_ones_connection(site):
    site.pages[("public.example", "/")] = (200, "", "ok")
    await _proxy(b"GET http://public.example/ HTTP/1.1\r\nHost: public.example\r\n\r\n"
                 b"GET http://inner.example/ HTTP/1.1\r\nHost: inner.example\r\n\r\n")
    assert [s[1] for s in site.seen] == ["public.example"]


@pytest.mark.asyncio
@pytest.mark.parametrize("raw", [
    b"GET / HTTP/1.1\r\nHost: public.example\r\n\r\n",                      # not a proxy request
    b"GET file:///etc/passwd HTTP/1.1\r\n\r\n",
    b"CONNECT public.example HTTP/1.1\r\n\r\n",                             # no port
    b"CONNECT x@public.example:443 HTTP/1.1\r\n\r\n",
    b"POST http://public.example/ HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n",
    b"nonsense\r\n\r\n",
])
async def test_anything_else_is_an_error_answer(site, raw):
    assert not (await _proxy(raw)).startswith(b"HTTP/1.1 200")
    assert site.seen == []


@pytest.mark.asyncio
async def test_the_next_address_is_tried_and_a_dead_site_is_a_502(site, monkeypatch):
    tried = []

    async def refuse(ip, port):
        tried.append(ip)
        raise ConnectionRefusedError()

    monkeypatch.setattr(egress, "_dial", refuse)
    monkeypatch.setattr(url_safety, "_lookup", lambda h: [(0, 0, 0, 0, ("2606:4700::1", 0)),
                                                          (0, 0, 0, 0, ("93.184.216.34", 0))])
    assert (await _proxy(b"CONNECT public.example:443 HTTP/1.1\r\n\r\n")).startswith(b"HTTP/1.1 502")
    assert tried == ["93.184.216.34", "2606:4700::1"]


@pytest.mark.asyncio
async def test_one_proxy_a_loop_and_loopback_is_not_bypassed(site):
    first, second = await egress.launch_options(), await egress.launch_options()
    assert first == second
    assert first["proxy"]["server"].startswith("http://127.0.0.1:")
    assert first["proxy"]["bypass"] == "<-loopback>"


@pytest.mark.asyncio
async def test_an_operators_own_proxy_stays_in_charge(monkeypatch):
    monkeypatch.setattr(egress, "getproxies", lambda: {"https": "http://proxy.corp:3128"})
    assert await egress.launch_options() == {}

    routes = []

    class _Ctx:
        async def route(self, pattern, handler):
            routes.append(handler)

        async def new_page(self):
            async def add_init_script(_s):
                return None
            return types.SimpleNamespace(add_init_script=add_init_script)

    async def new_context(**_kw):
        return _Ctx()

    await browser._new_page(types.SimpleNamespace(new_context=new_context))
    assert routes == [browser._check_request]   # each request is checked instead


@pytest.mark.asyncio
@pytest.mark.parametrize("url,allowed", [
    ("https://public.example/a.js", True), ("data:image/png;base64,AA", True),
    ("http://inner.example/", False), ("http://127.0.0.1:8000/", False), ("file:///etc/passwd", False),
])
async def test_the_request_check(site, url, allowed):
    done = []

    async def fallback():
        done.append(True)

    async def abort():
        done.append(False)

    await browser._check_request(types.SimpleNamespace(
        request=types.SimpleNamespace(url=url), fallback=fallback, abort=abort))
    assert done == [allowed]


# ── guarded_goto ─────────────────────────────────────────────────────────────

class _Page:
    def __init__(self, lands_on=None):
        self.url, self.opened, self._lands_on = "about:blank", [], lands_on

    async def goto(self, url, **kw):
        self.opened.append((url, kw))
        self.url = self._lands_on or url
        return "response"


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "file:///root/.linkedin_api/li_cookies.json", "http://169.254.169.254/latest/meta-data/",
    "http://inner.example/", "http://0x7f000001/", "javascript:alert(1)", "view-source:http://public.example/",
    "http://10.0.0.1\\@public.example/", "ftp://public.example/", "careers.public.example", "",
])
async def test_a_refused_address_is_never_opened(site, url):
    page = _Page()
    with pytest.raises(UnsafeURLError):
        await browser.guarded_goto(page, url)
    assert page.opened == []


@pytest.mark.asyncio
async def test_a_public_address_opens_with_the_callers_options(site):
    page = _Page()
    assert await browser.guarded_goto(page, "https://public.example/jobs", timeout=5) == "response"
    assert page.opened == [("https://public.example/jobs", {"timeout": 5})]


@pytest.mark.asyncio
@pytest.mark.parametrize("landed", ["http://inner.example/admin", "http://127.0.0.1:8000/", "chrome-error://chromewebdata/"])
async def test_the_page_it_ended_on_is_checked_too(site, landed):
    with pytest.raises(UnsafeURLError):
        await browser.guarded_goto(_Page(lands_on=landed), "https://public.example/jobs")


# ── Real Chromium ────────────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def chromium(site):
    from playwright.async_api import async_playwright
    pw = await async_playwright().start()
    try:
        extra = {"executable_path": os.environ["JN_TEST_CHROMIUM"]} if os.getenv("JN_TEST_CHROMIUM") else {}
        b = await pw.chromium.launch(headless=True, args=browser._STEALTH_ARGS, **extra,
                                     **await egress.launch_options())
    except Exception as e:
        await pw.stop()
        pytest.skip(f"no Chromium: {type(e).__name__}")
    yield b
    await b.close()
    await pw.stop()


@pytest.mark.asyncio
async def test_chromium_reads_a_public_page_through_the_proxy(site, chromium):
    site.pages[("public.example", "/jobs")] = (200, "", "<h1>Open roles</h1>")
    page = await browser._new_page(chromium)
    await browser.guarded_goto(page, "http://public.example/jobs")
    assert await page.inner_text("h1") == "Open roles"


@pytest.mark.asyncio
@pytest.mark.parametrize("internal", ["inner.example", "10.0.0.5", "127.0.0.1", "169.254.169.254"])
async def test_chromium_cannot_be_led_inside(site, chromium, internal):
    """By redirect, by script, by frame or by request: no connection to the internal host is made,
    and a page that ends there is refused before it is read."""
    site.pages[(internal, "/")] = (200, "Access-Control-Allow-Origin: *\r\n", INTERNAL)
    site.pages[("public.example", "/redirect")] = (302, f"Location: http://{internal}/\r\n", "")
    site.pages[("public.example", "/page")] = (200, "", (
        f"<iframe src='http://{internal}/'></iframe><img src='http://{internal}/i'>"
        f"<script>fetch('http://{internal}/').then(r => r.text()).then(t => document.title = t)"
        f".catch(() => document.title = 'refused')</script>"))
    site.pages[("public.example", "/script")] = (200, "", f"<script>location = 'http://{internal}/'</script>")

    page = await browser._new_page(chromium)
    with pytest.raises(Exception):   # UnsafeURLError, or Chromium's own error for the refusal
        await browser.guarded_goto(page, "http://public.example/redirect")

    page = await browser._new_page(chromium)
    await browser.guarded_goto(page, "http://public.example/page")
    await page.wait_for_function("document.title === 'refused'", timeout=5000)
    assert INTERNAL not in await page.content()
    for frame in page.frames:
        assert INTERNAL not in await frame.content()

    page = await browser._new_page(chromium)
    with pytest.raises(UnsafeURLError):
        await browser.guarded_goto(page, "http://public.example/script")
        await page.wait_for_timeout(1000)
        await browser.assert_still_public(page)

    assert {host for _m, host, _p, _b in site.seen} == {"public.example"}


@pytest.mark.asyncio
async def test_the_request_check_lets_a_public_page_load(site, chromium, monkeypatch):
    """The fallback for an operator's own proxy: requests are checked one by one."""
    monkeypatch.setattr(egress, "behind_operator_proxy", lambda: True)
    site.pages[("public.example", "/")] = (200, "", "<h1>Jobs</h1><iframe src='http://inner.example/'></iframe>")
    page = await browser._new_page(chromium)
    await browser.guarded_goto(page, "http://public.example/")
    assert await page.inner_text("h1") == "Jobs"
    assert {host for _m, host, _p, _b in site.seen} == {"public.example"}


@pytest.mark.asyncio
async def test_a_name_that_moves_inside_after_the_check_is_not_reached(site, chromium, monkeypatch):
    """DNS rebinding: the first lookup is public, every later one is not."""
    answers = iter(["93.184.216.34"])
    monkeypatch.setattr(url_safety, "_lookup", lambda host: [(0, 0, 0, 0, (next(answers, "127.0.0.1"), 0))])
    site.pages[("public.example", "/jobs")] = (200, "", INTERNAL)
    page = await browser._new_page(chromium)
    await browser.guarded_goto(page, "http://public.example/jobs")   # opens the proxy's empty 403
    assert INTERNAL not in await page.content()
    assert site.seen == [] and site.dialled == []
