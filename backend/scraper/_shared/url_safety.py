"""URL safety checks to prevent SSRF: anyone who can submit a job URL could otherwise
make the backend fetch cloud metadata, internal services, or LAN peers, including via redirect/DNS rebinding.

The guard resolves the host once and hands back a `ResolvedURL` whose request target is
the *resolved IP literal* — the original hostname only survives as the `Host` header and
the TLS SNI/certificate name. Nothing re-resolves between the check and the connection,
so a DNS record that flips to 127.0.0.1 after validation (classic rebinding) can no
longer be reached, and the URL the HTTP client is given is built from resolver output
rather than from the user's string.

What to use:
- `check_fetch_url_syntax`: no DNS, for a URL a user saves (company and search addresses);
- `safe_get`: one page, with the redirects followed by hand;
- `public_client`: an httpx.AsyncClient (GET and POST) for the ATS handlers and the job boards;
- `curl_session.public_session`: the same rules for the sites that refuse Python's TLS fingerprint;
- `size_cap`: only the size limit, for a client that asks one fixed API host and follows no redirect;
- `browser.guarded_goto`: a page opened in Chromium, whose own connections go through egress.py.

The rule is "a public host", not a list of vendors: a company's own career domain is a normal
address. The owner's local LLM addresses and `proxy_url` are owner-only settings, are meant to
be private, and never come here.
"""
import asyncio
import ipaddress
import json
import logging
import re
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit
from urllib.request import getproxies, proxy_bypass

import httpx

logger = logging.getLogger("jobnavigator.url_safety")

MAX_REDIRECTS = 3
MAX_CLIENT_REDIRECTS = 10   # of one request of public_client or public_session
# The largest body read into memory, after decompression. A whole Ashby or Greenhouse board with
# its descriptions is several MB; a single page is far below this.
MAX_RESPONSE_BYTES = 50 * 1024 * 1024


class UnsafeURLError(ValueError):
    """Raised when a URL fails SSRF validation."""


class NameNotResolvedError(UnsafeURLError):
    """The name could not be looked up here, so nothing is known about where it leads."""


class ResponseTooLargeError(httpx.HTTPError):
    """The site sent more than the size cap; reading stopped there."""


# RFC 6598 carrier-grade NAT: Python's ipaddress does NOT flag this as private,
# but Tailscale and some self-hosting overlay nets live here, so it's off-limits.
_CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")
# RFC 6052 NAT64 well-known prefix: 64:ff9b::/96 embeds an IPv4 address in the low 32 bits.
_NAT64_NET = ipaddress.ip_network("64:ff9b::/96")


def _addr_is_public(addr) -> bool:
    """True iff a parsed ipaddress object is globally routable (no embedded-IPv4 unwrapping)."""
    if addr.is_private or addr.is_loopback or addr.is_link_local:
        return False
    if addr.is_multicast or addr.is_reserved or addr.is_unspecified:
        return False
    if isinstance(addr, ipaddress.IPv4Address) and addr in _CGNAT_NET:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.is_site_local:
        return False
    return True


def _embedded_ipv4s(addr: ipaddress.IPv6Address):
    """Yield every IPv4 address an IPv6 address carries inside it (v4-mapped, 6to4, Teredo, NAT64).

    `::ffff:127.0.0.1`, `2002:7f00:1::` and `64:ff9b::7f00:1` are all IPv6 addresses that
    Python does not consider private but that a dual-stack host will happily route to 127.0.0.1.
    """
    for candidate in (addr.ipv4_mapped, addr.sixtofour):
        if candidate is not None:
            yield candidate
    teredo = addr.teredo
    if teredo is not None:
        yield from teredo
    if addr in _NAT64_NET:
        yield ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)


def _is_public_ip(ip: str) -> bool:
    """True iff ip is a globally routable public address (rejects private, loopback, link-local/cloud-metadata, multicast, reserved, RFC 6598 CGNAT, and any IPv6 form embedding a non-public IPv4)."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if not _addr_is_public(addr):
        return False
    if isinstance(addr, ipaddress.IPv6Address):
        for v4 in _embedded_ipv4s(addr):
            if not _addr_is_public(v4):
                return False
    return True


def _inet_aton_ipv4(host: str):
    """Parse the legacy `inet_aton` IPv4 spellings the C resolver still accepts, or None.

    `http://2130706433/`, `http://0x7f000001/`, `http://0177.0.0.1/` and `http://127.1/`
    all reach 127.0.0.1 through glibc even though `ipaddress.ip_address()` rejects them.
    """
    parts = host.split(".")
    if not 1 <= len(parts) <= 4:
        return None
    values = []
    for part in parts:
        if not part:
            return None
        try:
            if part.lower().startswith("0x"):
                value = int(part, 16)
            elif part.startswith("0") and len(part) > 1:
                value = int(part, 8)
            elif part.isdigit():
                value = int(part, 10)
            else:
                return None
        except ValueError:
            return None
        if value < 0:
            return None
        values.append(value)
    if any(v > 0xFF for v in values[:-1]):
        return None
    # The final part absorbs all remaining bytes (127.1 == 127.0.0.1).
    if values[-1] >= 256 ** (4 - (len(values) - 1)):
        return None
    number = values[-1]
    for i, value in enumerate(values[:-1]):
        number += value << (8 * (3 - i))
    try:
        return ipaddress.IPv4Address(number)
    except ValueError:
        return None


def _literal_ip(host: str):
    """Return the IP a host string *is* (textual or legacy numeric form), or None if it is a name."""
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    return _inet_aton_ipv4(host)


@dataclass(frozen=True)
class ResolvedURL:
    """A URL that passed SSRF validation, pinned to the public IPs it resolved to.

    The request target is assembled from `ips` (resolver output) plus literals — the
    user's URL only contributes the path and query. `host_header` and `sni_hostname`
    carry the original name so virtual hosting and TLS certificate verification still
    work. `ips` keeps every validated answer, IPv4 first, so a host whose AAAA record is
    unreachable from this container still connects over IPv4 (httpx used to do that walk
    itself; pinning takes it over).
    """

    logical_url: str
    tls: bool
    ips: tuple
    port: object
    host_header: str
    sni_hostname: str
    path_and_query: str

    @property
    def ip(self) -> str:
        return self.ips[0]

    def authority(self, ip: str) -> str:
        """`ip[:port]`, bracketed for IPv6 — built only from resolver output."""
        host = f"[{ip}]" if ":" in ip else ip
        return f"{host}:{self.port}" if self.port else host

    @property
    def request_url(self) -> str:
        return ("https://" if self.tls else "http://") + self.authority(self.ip) + self.path_and_query

    def __str__(self) -> str:  # logs should show the human URL, not the pinned one
        return self.logical_url


def _ascii_host(host: str) -> str:
    """IDNA-encode a hostname so it is safe to put in a Host header."""
    try:
        return host.encode("idna").decode("ascii")
    except Exception:
        return host


def _pin(scheme: str, ips: list, port, host: str, path: str, query: str, logical: str) -> ResolvedURL:
    """Assemble the pinned target from resolver output; the user URL contributes path + query only."""
    ascii_host = _ascii_host(host)
    port_part = f":{port}" if port else ""
    return ResolvedURL(
        logical_url=logical,
        # A literal choice, not the parsed scheme, so the request target is never wholly user text.
        tls=(scheme == "https"),
        # IPv4 first: a v4-only container must not stall on an AAAA answer.
        ips=tuple(sorted(ips, key=lambda ip: ":" in ip)),
        port=port,
        host_header=ascii_host + port_part,
        sni_hostname=ascii_host,
        path_and_query=(path or "/") + (("?" + query) if query else ""),
    )


def _lookup(host: str) -> list:
    """The one DNS lookup of this module (tests replace it)."""
    return socket.getaddrinfo(host, None)


def resolve_public_http_url(url: str) -> ResolvedURL:
    """Validate `url` and pin it to one resolved public IP; raise UnsafeURLError otherwise.

    Every A/AAAA record must be public — a host that mixes one public and one private
    answer is refused outright rather than raced.
    """
    if not url:
        raise UnsafeURLError("Empty URL")
    try:
        parsed = urlsplit(url)
    except ValueError as e:  # http://[broken/
        raise UnsafeURLError(f"Malformed URL: {e}") from e
    # A browser reads a backslash as "/", urlsplit does not: http://10.0.0.1\@example.com/ is
    # example.com here and 10.0.0.1 in Chromium.
    if "\\" in parsed.netloc:
        raise UnsafeURLError("Malformed authority in URL: backslash")
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise UnsafeURLError(f"Scheme must be http or https, got {parsed.scheme!r}")
    try:
        host = parsed.hostname
        port = parsed.port
    except ValueError as e:  # a bogus port, e.g. http://host:notaport/
        raise UnsafeURLError(f"Malformed authority in URL: {e}") from e
    if not host:
        raise UnsafeURLError("Missing host")

    literal = _literal_ip(host)
    if literal is not None:
        if not _is_public_ip(str(literal)):
            raise UnsafeURLError(f"Host {host!r} is a non-public IP")
        return _pin(scheme, [str(literal)], port, host, parsed.path, parsed.query, url)

    try:
        infos = _lookup(host)
    except (OSError, UnicodeError) as e:   # gaierror, or a label the idna codec refuses
        raise NameNotResolvedError(f"DNS resolution failed for {host!r}: {e}") from e

    if not infos:
        raise UnsafeURLError(f"No DNS records for {host!r}")

    ips = []
    for info in infos:
        ip = info[4][0]
        if not _is_public_ip(ip):
            raise UnsafeURLError(f"{host!r} resolves to non-public address {ip}")
        if ip not in ips:
            ips.append(ip)

    if not ips:
        raise UnsafeURLError(f"No usable address for {host!r}")
    return _pin(scheme, ips, port, host, parsed.path, parsed.query, url)


def assert_public_http_url(url: str) -> None:
    """Raise UnsafeURLError if url is not a safe public http(s) URL; requires ALL resolved A/AAAA records to be public, rejecting classic DNS-rebinding payloads."""
    resolve_public_http_url(url)


async def assert_public_http_url_async(url: str) -> None:
    """Async version of `assert_public_http_url`: DNS runs in a worker thread.

    `socket.getaddrinfo()` blocks. Calling the sync guard from async code stalls
    the whole event loop for the duration of the lookup; a batch description
    fetch (one lookup per job) then freezes every HTTP request, including
    `/health`. Use this from async paths.
    """
    await asyncio.to_thread(assert_public_http_url, url)


async def _resolve_public_http_url_async(url: str) -> ResolvedURL:
    """Async wrapper — runs DNS lookup on a worker thread."""
    return await asyncio.to_thread(resolve_public_http_url, url)


async def safe_get(
    url: str,
    *,
    timeout: float = 15.0,
    headers: dict | None = None,
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> httpx.Response:
    """httpx.get with SSRF protection and a size cap (ResponseTooLargeError).

    Each hop is resolved once and fetched from the resolved IP (Host header + TLS SNI keep
    the site working), so nothing can rebind between check and connect. Up to
    MAX_REDIRECTS Location targets are re-validated the same way; anything unsafe in the
    chain raises UnsafeURLError.
    """
    logical = url
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False,
                                 event_hooks=size_cap(max_bytes)) as client:
        for _ in range(MAX_REDIRECTS + 1):
            target = await _resolve_public_http_url_async(logical)
            request_headers = dict(headers or {})
            request_headers["Host"] = target.host_header
            # Built here from resolver output and string literals — the URL the client
            # receives is never the caller's string.
            prefix = "https://" if target.tls else "http://"
            resp = None
            connect_error = None
            for ip in target.ips:
                try:
                    resp = await client.get(
                        prefix + target.authority(ip) + target.path_and_query,
                        headers=request_headers,
                        extensions={"sni_hostname": target.sni_hostname},
                    )
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                    connect_error = e  # try the next validated address (v6 → v4)
            if resp is None:
                raise connect_error
            if resp.is_redirect:
                loc = resp.headers.get("location")
                if not loc:
                    _relabel(resp, logical)
                    return resp
                logical = urljoin(logical, loc)
                continue
            _relabel(resp, logical)
            return resp
        raise UnsafeURLError(f"Too many redirects (>{MAX_REDIRECTS}) starting at {url!r}")


def _relabel(resp, logical: str) -> None:
    """Point `resp.url` back at the hostname URL — callers use it to resolve relative asset links, and the pinned IP URL would send those to the wrong origin."""
    try:
        resp.request.url = httpx.URL(logical)
    except Exception:  # a mock, or a response without a request attached
        pass


def size_cap(max_bytes: int = MAX_RESPONSE_BYTES) -> dict:
    """httpx event hooks that read each body here, counting decompressed bytes, and stop at
    `max_bytes`: `client.get` would otherwise buffer whatever the site sends."""
    async def read(response):
        size, chunks = 0, []
        async for chunk in response.aiter_bytes():
            size += len(chunk)
            if size > max_bytes:
                raise ResponseTooLargeError(f"The response is larger than {max_bytes // (1024 * 1024)} MB")
            chunks.append(chunk)
        response._content = b"".join(chunks)   # what aread() stores; it returns this as it is
    return {"response": [read]}


# ── The HTTP client of the ATS handlers ──────────────────────────────────────

def environment_proxy(url: str) -> str | None:
    """The operator's own HTTP(S)_PROXY for `url`, or None (NO_PROXY honoured). httpx and
    Chromium both use it by themselves; code that replaces their connection handling must
    keep doing so, or an install that only reaches the internet that way stops working."""
    parts = urlsplit(url)
    proxies = getproxies()
    proxy = proxies.get(parts.scheme) or proxies.get("all")
    return proxy if proxy and not proxy_bypass(parts.hostname or "") else None


async def resolve_unless_proxied(url: str, proxy: str | None):
    """The checked address of `url`. None when the operator's proxy opens the connection and this
    server cannot look the name up, as on a network where only the proxy can: the proxy then
    decides where it may go. A private address or a local name written out is refused all the same."""
    try:
        return await _resolve_public_http_url_async(url)
    except NameNotResolvedError:
        if not proxy:
            raise
        check_fetch_url_syntax(url)
        return None


class _PublicTransport(httpx.AsyncBaseTransport):
    """Checks and pins every request of one client, so the redirects httpx follows by itself are
    checked too. Each host is resolved once per client and has its own connection pool: two names
    on one IP must not share a TLS connection made for the other.

    Behind the operator's own proxy the address is checked, but the proxy opens the connection
    by name, so nothing is pinned there."""

    def __init__(self):
        self._hosts: dict = {}

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        key = (request.url.scheme, request.url.host, request.url.port)
        if key not in self._hosts:
            proxy = environment_proxy(url)
            target = await resolve_unless_proxied(url, proxy)
            self._hosts[key] = (None if proxy else target, httpx.AsyncHTTPTransport(proxy=proxy))
        target, transport = self._hosts[key]
        if target is None:
            return await transport.handle_async_request(request)
        error = None
        for ip in target.ips:
            pinned = httpx.Request(request.method, request.url.copy_with(host=ip), headers=request.headers,
                                   stream=request.stream,
                                   extensions={**request.extensions, "sni_hostname": target.sni_hostname})
            try:
                return await transport.handle_async_request(pinned)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                error = e   # try the next validated address (v4 → v6)
        raise error

    async def aclose(self) -> None:
        for _target, transport in self._hosts.values():
            await transport.aclose()


def public_client(timeout: float = 30, max_bytes: int = MAX_RESPONSE_BYTES, *, follow_redirects: bool = True,
                  headers: dict | None = None, mounts: dict | None = None) -> httpx.AsyncClient:
    """An httpx.AsyncClient that reaches public http(s) hosts only, on every hop of a redirect,
    and reads at most `max_bytes` a response. For any request whose host, or whose first link,
    comes from a user or a posting. Raises UnsafeURLError / ResponseTooLargeError.

    `mounts` replaces the checked transport for the hosts it names, so name only a board's own
    fixed https host there; a redirect away from it is checked again."""
    return httpx.AsyncClient(timeout=timeout, follow_redirects=follow_redirects, max_redirects=MAX_CLIENT_REDIRECTS,
                             headers=headers, mounts=mounts,
                             transport=_PublicTransport(), event_hooks=size_cap(max_bytes))


# ── Saved addresses: the check without DNS ───────────────────────────────────

# Names that never leave a private network (RFC 6761/6762/8375 and common router defaults).
_LOCAL_SUFFIXES = ("localhost", "local", "localdomain", "internal", "intranet", "lan", "home", "corp",
                   "home.arpa")
_CONTROL_OR_SPACE = re.compile(r"[\x00-\x20\x7f]")


def check_fetch_url_syntax(url: str) -> None:
    """Raise UnsafeURLError, with a message for the user, when a saved address can never be
    fetched safely: not http(s), no host, a private address or a local name. Pure: no DNS, so a
    public-looking name that resolves inward passes here and is refused at fetch time.

    Reads a Phenom entry (`POST|https://host/widgets|{json}`) by its endpoint and its JSON."""
    text = (url or "").strip()
    if text.upper().startswith("POST|"):
        _kind, endpoint, *payload = text.split("|", 2)
        try:
            body = json.loads(re.sub(r"\s+", " ", payload[0].strip())) if payload else {}
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise UnsafeURLError("The part after the second | must be a JSON object")
        text = endpoint.strip()
    try:
        parsed = urlsplit(text)
        host, _port = (parsed.hostname or "").rstrip("."), parsed.port
    except ValueError:
        raise UnsafeURLError("This is not a valid web address") from None
    if parsed.scheme not in ("http", "https"):
        raise UnsafeURLError("The address must start with http:// or https://")
    if not host or "\\" in parsed.netloc or _CONTROL_OR_SPACE.search(parsed.netloc):
        raise UnsafeURLError("This is not a valid web address")
    literal = _literal_ip(host)
    if literal is not None:
        if not _is_public_ip(str(literal)):
            raise UnsafeURLError("The address points to a private or local network")
    elif "." not in host or any(host == s or host.endswith("." + s) for s in _LOCAL_SUFFIXES):
        raise UnsafeURLError("The address points to a private or local network")


def check_search_url_syntax(url: str) -> None:
    """check_fetch_url_syntax for a search's `direct_url`, which may be empty or typed without
    its scheme (several sources read only its query string)."""
    text = (url or "").strip()
    if text:
        check_fetch_url_syntax(text if re.match(r"[a-zA-Z][a-zA-Z0-9+.\-]*:", text) else "https://" + text)


def without_credentials(url: str) -> str:
    """`url` without a `user:pass@`, for a message or a log line."""
    # no open-ended run in front of "://": on a long hyphenated text it is scanned again and again
    return re.sub(r"(://)[^\s/@?#]*@", r"\1", url or "")


def loggable_url(url: str) -> str:
    """A company or search address for a log line: without a login, query string or fragment, which
    hold search terms, filters and tokens. A Phenom entry (`POST|https://host/widgets|{json}`) is
    named by its endpoint."""
    text = (url or "").strip()
    if text.upper().startswith("POST|"):
        text = text.split("|", 2)[1].strip()
    return re.split(r"[?#]", without_credentials(text), maxsplit=1)[0][:200]
