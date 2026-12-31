"""Scraper errors shared by the ATS handlers."""
import asyncio
import json
import re


class BoardNotFoundError(RuntimeError):
    """The board itself is gone: the ATS answered 404/410 for the company's board (a
    renamed or closed company). Raised by the API handlers outside debug mode, so the
    company's run is recorded as an error, not as a quiet "no postings" warning
    (QA F6 / T3-03)."""


GONE_STATUSES = (404, 410)


def raise_if_board_gone(status_code: int, ats: str, slug: str) -> None:
    if status_code in GONE_STATUSES:
        raise BoardNotFoundError(f"{ats} board '{slug}' not found (HTTP {status_code})")


_NET_ERRORS = {
    "ERR_NAME_NOT_RESOLVED": "The site's name could not be found",
    "ERR_CONNECTION_REFUSED": "The site refused the connection",
    "ERR_CONNECTION_RESET": "The site closed the connection",
    "ERR_TUNNEL_CONNECTION_FAILED": "The site could not be reached, or it leads to an address that is not public",
    "ERR_TOO_MANY_REDIRECTS": "The site redirects in a loop",
}


def clean_error_text(text: str, limit: int = 200) -> str:
    """The first line of an error message, without what a URL in it may carry: a login before the
    host, and a query string (search terms, tokens)."""
    from backend.scraper._shared.url_safety import without_credentials
    line = next((ln.strip() for ln in str(text or "").splitlines() if ln.strip()), "")
    line = re.sub(r"(?i)(https?://[^\s?\"'<>]+)\?[^\s\"'<>]*", r"\1", without_credentials(line))
    return line if len(line) <= limit else line[:limit - 1] + "…"


def readable_fetch_error(e: BaseException) -> str:
    """What went wrong with one careers page, for the person who saved its address. Says nothing
    about what an internal name resolved to."""
    import httpx
    from backend.scraper._shared.url_safety import ResponseTooLargeError, UnsafeURLError
    if isinstance(e, UnsafeURLError):
        if "DNS" in str(e):
            return "The site's name could not be found"
        return "This address is not allowed: it is not a public http(s) site, or it redirects to one that is not"
    if isinstance(e, json.JSONDecodeError):
        return "The site did not answer with job data (expected JSON); check the address"
    if isinstance(e, (httpx.TimeoutException, asyncio.TimeoutError)) or type(e).__name__ == "TimeoutError":
        return "The site did not answer in time"
    if isinstance(e, httpx.TransportError):
        return "Could not connect to the site"
    if isinstance(e, (ResponseTooLargeError, RuntimeError)):   # the handlers' own words
        return clean_error_text(e) or type(e).__name__
    net = re.search(r"net::(ERR_[A-Z_]+)", str(e))
    if net:
        return _NET_ERRORS.get(net.group(1), f"The browser could not open the page ({net.group(1)})")
    return clean_error_text(f"{type(e).__name__}: {e}")
