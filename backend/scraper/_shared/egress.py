"""The way out for every scraping browser: a small proxy on 127.0.0.1 that reaches public hosts only.

Checking an address before `page.goto` is not enough. Chromium looks the name up again (so a DNS
record can change in between), follows redirects that `page.route` never sees, and the page itself
can navigate or request anything. With `--proxy-server` Chromium opens no connection of its own:
every one arrives here by name, is resolved once, checked with the same rule as `safe_get`
(url_safety.py) and opened to the address that was checked.

- CONNECT (https, wss, ws) is a blind tunnel; TLS stays end to end, so the certificate is still
  checked by Chromium against the site's name.
- Plain http is forwarded one request per connection, so a second request for another host cannot
  ride on a connection opened for the first.
- An operator's own HTTP(S)_PROXY stays in charge instead (see `launch_options`).

Not covered: WebRTC's UDP packets, which no HTTP proxy carries. They can probe an internal address
but bring no answer back to the page.
"""
import asyncio
import logging
import re
from urllib.request import getproxies

from backend.scraper._shared import url_safety

logger = logging.getLogger("jobnavigator.scraper.egress")

CONNECT_TIMEOUT = 15
IDLE_TIMEOUT = 120
_HEAD_LIMIT = 256 * 1024     # cookies and long search URLs
_AUTHORITY = re.compile(r"[^\s/@\\]+:\d{1,5}")
_HOP_HEADERS = (b"connection", b"proxy-connection", b"proxy-authorization", b"keep-alive")

_servers: dict = {}   # event loop -> its asyncio.Server; the app has one loop, tests one each


async def _dial(ip: str, port: int):
    """The one place a connection is opened (tests replace it)."""
    return await asyncio.open_connection(ip, port)


async def _connect(url: str):
    """(reader, writer) to the host of `url`, at an address that passed the check."""
    target = await url_safety._resolve_public_http_url_async(url)
    error = None
    for ip in target.ips:
        try:
            return await asyncio.wait_for(_dial(ip, target.port or (443 if target.tls else 80)), CONNECT_TIMEOUT)
        except (OSError, asyncio.TimeoutError) as e:
            error = e
    raise error


async def _pump(reader, writer, left: int | None = None) -> None:
    """Copy until the reader ends, `left` bytes were copied, or nothing came for a while."""
    while left is None or left > 0:
        chunk = await asyncio.wait_for(reader.read(65536 if left is None else min(left, 65536)), IDLE_TIMEOUT)
        if not chunk:
            return
        writer.write(chunk)
        await writer.drain()
        left = None if left is None else left - len(chunk)


async def _tunnel(reader, writer, up_reader, up_writer) -> None:
    """Both directions at once; the tunnel ends when either side does."""
    pumps = [asyncio.ensure_future(_pump(reader, up_writer)), asyncio.ensure_future(_pump(up_reader, writer))]
    try:
        await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for pump in pumps:
            pump.cancel()
        await asyncio.gather(*pumps, return_exceptions=True)


def _plain_request(method: bytes, url: str, lines: list) -> tuple[bytes, int]:
    """(request head for the site, body length) of an absolute-form http request."""
    length, kept = 0, []
    for line in lines:
        name, _, value = line.partition(b":")
        name = name.strip().lower()
        if name == b"transfer-encoding":
            raise ValueError("chunked request body")   # browsers send a length over HTTP/1.1
        if name == b"content-length":
            length = int(value)
        if name not in _HOP_HEADERS:
            kept.append(line)
    path = re.sub(r"^[^/?#]*", "", url.split("://", 1)[1]) or "/"
    path = path if path.startswith("/") else "/" + path
    head = [method + b" " + path.encode("latin-1") + b" HTTP/1.1", *kept, b"Connection: close", b"", b""]
    return b"\r\n".join(head), length


async def _handle(reader, writer) -> None:
    up_writer = None
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), IDLE_TIMEOUT)
        request, *lines = head[:-4].split(b"\r\n")
        method, target, _version = request.split(b" ", 2)
        target = target.decode("latin-1")
        tunnel = method == b"CONNECT"
        if tunnel and not _AUTHORITY.fullmatch(target) or not tunnel and not target.startswith("http://"):
            raise ValueError("not a proxy request")
        up_reader, up_writer = await _connect(f"https://{target}/" if tunnel else target)
        if tunnel:
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await writer.drain()
            await _tunnel(reader, writer, up_reader, up_writer)
        else:
            request_head, length = _plain_request(method, target, lines)
            up_writer.write(request_head)
            await _pump(reader, up_writer, length)
            await up_writer.drain()
            await _pump(up_reader, writer)
    except url_safety.UnsafeURLError as e:
        logger.warning(f"Blocked a browser connection: {e}")
        writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
    except (OSError, ValueError, EOFError, asyncio.TimeoutError, asyncio.LimitOverrunError):
        if up_writer is None:   # nothing sent yet; EOFError is a connection opened and dropped unused
            writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
    finally:
        for w in (writer, up_writer):
            if w is not None:
                w.close()


async def launch_options() -> dict:
    """Keyword arguments for `chromium.launch` that send all its traffic through the proxy of
    this event loop (started on first use, ends with the loop). Empty when the operator set
    HTTP(S)_PROXY: Chromium uses that by itself, and connecting past it could fail or evade it;
    `browser._new_page` then checks each request instead."""
    if behind_operator_proxy():
        return {}
    loop = asyncio.get_running_loop()
    for closed in [known for known in _servers if known.is_closed()]:
        del _servers[closed]
    server = _servers.get(loop)
    if server is None or not server.is_serving():
        server = _servers[loop] = await asyncio.start_server(_handle, "127.0.0.1", 0, limit=_HEAD_LIMIT)
    port = server.sockets[0].getsockname()[1]
    # Chromium skips a proxy for loopback and link-local addresses unless told not to.
    return {"proxy": {"server": f"http://127.0.0.1:{port}", "bypass": "<-loopback>"}}


def behind_operator_proxy() -> bool:
    return any(getproxies().get(k) for k in ("http", "https", "all"))
