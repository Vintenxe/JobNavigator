"""Playwright lifecycle + stealth constants shared across all scraper modules."""
import logging
from playwright.async_api import async_playwright

from backend.scraper._shared import egress, url_safety

logger = logging.getLogger("jobnavigator.scraper.browser")

_STEALTH_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--disable-features=IsolateOrigins,site-per-process",
    "--no-first-run",
    "--no-default-browser-check",
]
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


async def _get_browser():
    """Start Playwright and launch a browser with stealth settings.

    `start()` spawns a node driver process; if the chromium launch then fails
    (which is exactly what happens once the box is short on memory) that driver
    used to be left running, because callers only stop what they were handed.
    Each failed attempt leaked a process, so memory pressure fed on itself.
    """
    pw = await async_playwright().start()
    try:
        browser = await pw.chromium.launch(
            headless=True,
            args=_STEALTH_ARGS,
            **await egress.launch_options(),   # public hosts only, redirects and subresources too
        )
    except BaseException:
        try:
            await pw.stop()
        except Exception:
            logger.warning("Playwright driver failed to stop after a failed launch")
        raise
    return pw, browser


async def _new_page(browser, viewport=None):
    """Create a new page with stealth settings applied."""
    ctx = await browser.new_context(
        user_agent=_USER_AGENT,
        viewport=viewport or {"width": 1280, "height": 900},
        locale="en-US",
        timezone_id="America/New_York",
    )
    if egress.behind_operator_proxy():
        await ctx.route("**/*", _check_request)
    page = await ctx.new_page()
    # Hide webdriver flag
    await page.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
    """)
    # Stash context ref so page.close() can also close context
    page._stealth_ctx = ctx
    return page


async def _close_page(page):
    """Close a stealth page and its context."""
    try:
        ctx = getattr(page, '_stealth_ctx', None)
        await page.close()
        if ctx:
            await ctx.close()
    except Exception:
        pass


async def guarded_goto(page, url: str, **kwargs):
    """`page.goto` for an address a user or a posting supplied: http(s) on a public host only,
    and the page it ended on (after redirects) is checked too, before the caller reads it.
    Raises UnsafeURLError. What the browser really connects to is decided in egress.py; this
    check comes first so that a refused address is a clear message, and so that a scheme no
    proxy sees (`file:`) never loads."""
    await url_safety.assert_public_http_url_async(url)
    response = await page.goto(url, **kwargs)
    await assert_still_public(page, url)
    return response


async def assert_still_public(page, checked: str = None) -> None:
    """Raise UnsafeURLError when the page is no longer on a public http(s) address. Call it right
    before a screenshot or a read that happens some time after `guarded_goto`: the page's own
    script may have navigated."""
    landed = getattr(page, "url", None)
    if isinstance(landed, str) and landed != checked:
        await url_safety.assert_public_http_url_async(landed)


async def _check_request(route) -> None:
    """Request check for an install behind the operator's own proxy, where egress.py is not in the
    path. Weaker than it: Playwright does not report redirected requests here, so a redirect to an
    internal host is requested (if that proxy allows it) and refused only when the page is read."""
    url = route.request.url
    try:
        if not url.startswith(("data:", "blob:", "about:")):
            await url_safety.assert_public_http_url_async(url)
    except url_safety.UnsafeURLError as e:
        logger.warning(f"Blocked a browser request: {e}")
        await route.abort()
    else:
        await route.fallback()   # to a handler the page set itself, else on to the network
