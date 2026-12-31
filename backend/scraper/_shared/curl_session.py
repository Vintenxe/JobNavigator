"""curl_cffi's browser-like HTTP session with the address and size rules of url_safety.

Workday, hiring.cafe and Remote Rocketship sit behind Cloudflare, which refuses the TLS
fingerprint of Python's own HTTP clients; curl_cffi (installed with JobSpy) sends Chrome's. How a
request looks is left to curl_cffi. What this adds: every hop must be a public http(s) host and
curl connects to the address that was checked, redirects are followed here instead of by curl, and
a body is read up to a cap.
"""
from urllib.parse import urljoin, urlsplit, urlunsplit

from curl_cffi import CurlOpt
from curl_cffi.requests import AsyncSession

from backend.scraper._shared import url_safety
from backend.scraper._shared.url_safety import ResponseTooLargeError, UnsafeURLError

_REDIRECTS = (301, 302, 303, 307, 308)


class PublicSession(AsyncSession):
    """get / post of an AsyncSession. Raises UnsafeURLError / ResponseTooLargeError.

    Behind the operator's own proxy the address is checked, but the proxy opens the connection by
    name, as with url_safety.public_client."""

    def __init__(self, *, max_bytes: int = url_safety.MAX_RESPONSE_BYTES, **kwargs):
        super().__init__(allow_redirects=False, **kwargs)
        self._max_bytes = max_bytes
        self._checked: set = set()   # each host is looked up once a session

    async def _check(self, url: str) -> str:
        """The address to ask for, once its host is known to be public and curl is told where that
        host is. Built from the parsed parts, so curl cannot read another host out of the text."""
        parts = urlsplit(url)
        key = (parts.scheme.lower(), parts.netloc.lower())
        if key not in self._checked:
            target = await url_safety.resolve_unless_proxied(url, url_safety.environment_proxy(url))
            host = target.sni_hostname.rstrip(".") if target else ""
            if target and url_safety._literal_ip(host) is None:
                pin = f"{host}:{target.port or (443 if target.tls else 80)}:{','.join(target.ips)}"
                self.curl_options.setdefault(CurlOpt.RESOLVE, []).append(pin)
            self._checked.add(key)
        host = url_safety._ascii_host(parts.hostname.rstrip("."))
        host = f"[{host}]" if ":" in host else host
        netloc = f"{host}:{parts.port}" if parts.port else host
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, ""))

    async def _read(self, method: str, url: str, **kwargs):
        """One hop with its body, stopped at the cap (counted after decompression)."""
        size, chunks = 0, []

        def take(chunk: bytes) -> int:
            nonlocal size
            size += len(chunk)
            if size > self._max_bytes:
                raise ResponseTooLargeError(f"The response is larger than {self._max_bytes // (1024 * 1024)} MB")
            chunks.append(chunk)
            return len(chunk)

        try:
            resp = await super().request(method, url, content_callback=take, allow_redirects=False, **kwargs)
        except Exception as e:
            if size > self._max_bytes and not isinstance(e, ResponseTooLargeError):
                raise ResponseTooLargeError(str(e)) from None   # curl's own error for the stopped read
            raise
        resp.content = b"".join(chunks)
        return resp

    async def request(self, method, url, **kwargs):
        for _ in range(url_safety.MAX_CLIENT_REDIRECTS + 1):
            resp = await self._read(method, await self._check(url), **kwargs)
            location = resp.headers.get("location")
            if resp.status_code not in _REDIRECTS or not location:
                return resp
            url = urljoin(str(resp.url), location)
            kwargs.pop("params", None)   # already in the first address
            if resp.status_code in (301, 302, 303) and method not in ("GET", "HEAD"):
                # As curl and browsers do: the new address is read, the body is not sent again.
                method = "GET"
                for body in ("json", "data", "content"):
                    kwargs.pop(body, None)
        raise UnsafeURLError(f"Too many redirects (>{url_safety.MAX_CLIENT_REDIRECTS})")


def public_session(timeout: float = 30) -> PublicSession:
    return PublicSession(impersonate="chrome", timeout=timeout)
