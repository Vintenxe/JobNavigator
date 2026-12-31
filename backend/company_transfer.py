"""Tracked companies as one JSON file, and back: to move a list between installs or accounts, or
to share one by tier.

The file holds what a scrape needs (names, addresses, tier, filters, limits). It never holds notes,
résumé choices, the auto-scoring depth, jobs or run history, and a login typed into an address is
taken out. An import only adds companies, paused: nothing is scraped, looked up or scored until the
user resumes one. A company that is there already, under its name or an alias, is skipped and never
changed.
"""
import re

from backend.models.db import Company, get_company_all_names, utcnow
from backend.scraper._shared.url_safety import UnsafeURLError, check_fetch_url_syntax, without_credentials

FORMAT, VERSION = "jobnavigator-companies", 1
MAX_COMPANIES = 200
MAX_NAME, MAX_TEXT, MAX_URL = 200, 2000, 8000
MAX_LIST, MAX_URLS = 100, 20
MAX_INTERVAL = 60 * 24 * 30
MAX_PAGES = 20               # the most the company form takes
TIERS = (1, 2, 3)

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class TransferError(ValueError):
    """The file as a whole cannot be used; the message is for the user."""


def export_document(rows: list) -> dict:
    return {"format": FORMAT, "version": VERSION, "exported_at": utcnow().isoformat(), "companies": [{
        "name": c.name,
        "aliases": c.aliases or [],
        "tier": c.tier,
        "scrape_urls": [without_credentials(u) for u in c.scrape_urls or []],
        "title_include_expr": c.title_include_expr,
        "title_exclude_keywords": c.title_exclude_keywords or [],
        "max_pages": c.max_pages,
        "scrape_interval_minutes": c.scrape_interval_minutes,
        "wait_for_selector": c.wait_for_selector,
    } for c in rows]}


def _rows(document) -> list:
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise TransferError("This is not a JobNavigator company list")
    version = document.get("version")
    if version != VERSION or isinstance(version, bool):
        raise TransferError(f"This list has version {str(version)[:20]}; this release reads version {VERSION}")
    rows = document.get("companies")
    if not isinstance(rows, list) or not rows:
        raise TransferError("The list holds no companies")
    if len(rows) > MAX_COMPANIES:
        raise TransferError(f"The list holds {len(rows)} companies, {MAX_COMPANIES} at most. Split it into smaller files.")
    return rows


def _text(row, key, what, limit) -> str | None:
    value = row.get(key)
    if value is None:
        return None
    value = " ".join(value.split()) if isinstance(value, str) else None
    if value is None or _CONTROL_RE.search(value) or len(value) > limit:
        raise ValueError(f"{what} must be text of at most {limit} characters")
    return value or None


def _texts(row, key, what, limit, most) -> list:
    value = row.get(key)
    if value is None:
        return []
    ok = isinstance(value, list) and len(value) <= most and all(isinstance(v, str) for v in value)
    out = [t for t in (" ".join(v.split()) for v in value) if t] if ok else []
    if not ok or any(len(t) > limit or _CONTROL_RE.search(t) for t in out):
        raise ValueError(f"{what} must be a list of at most {most} texts")
    return out


def _whole(row, key, what, low, high) -> int | None:
    value = row.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{what} must be a whole number from {low} to {high}")
    return value


def _fields(row) -> dict:
    """The company's columns, or ValueError with what is wrong, for the user."""
    if not isinstance(row, dict):
        raise ValueError("This entry is not a company")
    name = _text(row, "name", "The name", MAX_NAME)
    if not name:
        raise ValueError("The name is missing")
    urls = _texts(row, "scrape_urls", "Addresses", MAX_URL, MAX_URLS)
    for url in urls:
        try:
            check_fetch_url_syntax(url)
        except UnsafeURLError as e:
            raise ValueError(f"{without_credentials(url)[:120]}: {e}") from None
    return {
        "name": name,
        "aliases": _texts(row, "aliases", "Aliases", MAX_NAME, MAX_LIST),
        "tier": _whole(row, "tier", "The tier", TIERS[0], TIERS[-1]),
        "scrape_urls": urls,
        "title_include_expr": _text(row, "title_include_expr", "The title filter", MAX_TEXT),
        "title_exclude_keywords": _texts(row, "title_exclude_keywords", "Excluded titles", MAX_NAME, MAX_LIST),
        "max_pages": _whole(row, "max_pages", "Pages to read", 1, MAX_PAGES) or 5,
        "scrape_interval_minutes": _whole(row, "scrape_interval_minutes", "The scrape interval", 1, MAX_INTERVAL),
        "wait_for_selector": _text(row, "wait_for_selector", "The wait-for selector", MAX_TEXT),
    }


def import_document(db, document, *, dry_run: bool) -> dict:
    """{dry_run, created, counts: {add, skip, invalid}, companies: [{name, action, reason, tier,
    scrape_urls}]}. Rows that cannot be used are left out and say why; the others are added unless
    `dry_run`. The caller commits."""
    taken = set(get_company_all_names(db))
    out, counts = [], {"add": 0, "skip": 0, "invalid": 0}
    for row in _rows(document):
        fields, reason = {}, None
        try:
            fields = _fields(row)
        except ValueError as e:
            action, reason = "invalid", str(e)
        else:
            names = {n.lower() for n in [fields["name"], *fields["aliases"]]}
            clash = sorted(names & taken)
            action = "skip" if clash else "add"
            if clash:
                reason = ("You have this company already" if clash[0] == fields["name"].lower()
                          else f"“{clash[0]}” is a name or alias you have already")
            else:
                taken |= names
                if not dry_run:
                    db.add(Company(**fields, active=False, auto_scoring_depth="off", selected_resume_ids=[],
                                   playwright_enabled=True))
        counts[action] += 1
        shown = fields.get("name") or (row.get("name") if isinstance(row, dict) else None)
        out.append({"name": _CONTROL_RE.sub(" ", str(shown or "(no name)"))[:MAX_NAME], "action": action, "reason": reason,
                    "tier": fields.get("tier"), "scrape_urls": fields.get("scrape_urls", [])})
    return {"dry_run": dry_run, "created": 0 if dry_run else counts["add"], "counts": counts, "companies": out}
