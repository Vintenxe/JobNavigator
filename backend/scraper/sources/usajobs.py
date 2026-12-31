"""USAJOBS: federal job announcements from the official Search API.

Each account asks with its own key (Settings › USAJOBS); nothing is sent before one is saved, and
a new search starts paused (`SearchMode.needs_key`). The API is asked for one page at a time, with
a pause between pages, and a 429 leaves the source alone for as long as it says (cooldown.py), for
the account whose key it was: the others ask with their own.

NEVER RUN AGAINST THE LIVE API. The official documentation could not be opened when this was
written. What is known from excerpts of it: the address, the headers, `Keyword`,
`JobCategoryCode`, `HiringPath` and `SecurityClearanceRequired` with some of their codes,
semicolons between several values, `Page`, `ResultsPerPage` (500 at most), and the frame of the
answer. `_UNVERIFIED` lists the parameters that are not: they are sent only when the user sets
them, and `_contradicts` checks what it can again on our side. Every field of the answer is read
as if it could be missing or of another type. docs/vintenxe/USAJOBS.md has the full list.

What an announcement gives, and what it does not:
- the employer is the agency, never "USAJOBS";
- the pay and the grade are the range announced, not an offer; the text says so;
- hiring paths and clearance are quoted as the source states them, and what it leaves out is
  named as not given. Whether a person qualifies is the agency's decision, not ours.
"""
import asyncio
import logging
import re
from datetime import datetime, time, timedelta, timezone
from typing import Optional
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx

from backend.accounts.settings import get_setting, member_account
from backend.analyzer.work_arrangement import REMOTE
from backend.config import read_secret
from backend.models.db import Search, SessionLocal
from backend.scraper._shared import cooldown, job_boards
from backend.scraper._shared.html_text import html_to_text
from backend.scraper._shared.job_boards import (Board, BoardError, PartialListing, annual_usd, make_row,
                                                term_of)
from backend.scraper._shared.job_facts import _number, normalize_period
from backend.scraper.source_options import CLEARANCES, HIRING_PATHS, options_of

logger = logging.getLogger("jobnavigator.usajobs")

KEY = "usajobs"                       # mode, Job.source and, with the account, the cooldown key
API_URL = "https://data.usajobs.gov/api/Search"
PAGE_SIZE = 100                       # always sent: the documentation names two different defaults
MAX_PAGES = 10
PAGE_PAUSE_SECONDS = 1.0
EASTERN = ZoneInfo("America/New_York")

# option -> parameter, for the parameters no excerpt confirms. Sent only when set.
_UNVERIFIED = {"agencies": "Organization", "pay_min": "RemunerationMinimumAmount",
               "pay_max": "RemunerationMaximumAmount", "posted_within_days": "DatePosted"}
_UNVERIFIED_LOCATION = "LocationName"

# RateIntervalCode: the code list is not verified. An unlisted one leaves the period unknown.
_PERIODS = {"PA": "year", "PH": "hour", "PD": "day", "PER YEAR": "year", "PER HOUR": "hour",
            "PER DAY": "day"}


# ── the key ──────────────────────────────────────────────────────────────────

def _setting_or_env(db, key: str) -> str:
    """The account's own value; for the owner alone, else the environment (the file named by
    <NAME>_FILE, or <NAME>), like the provider keys. A member never reaches the owner's."""
    value = (get_setting(db, key) or "").strip()
    if value or member_account(db) is not None:
        return value
    try:
        return read_secret(key.upper()).strip()
    except RuntimeError as e:       # names the variable, never the path or the value
        raise BoardError(str(e)) from None


def _credentials() -> tuple[str, str]:
    db = SessionLocal()
    try:
        key, email = _setting_or_env(db, "usajobs_api_key"), _setting_or_env(db, "usajobs_email")
    finally:
        db.close()
    if not key or not email:
        missing = " and ".join(w for w, v in (("API key", key), ("email", email)) if not v)
        raise BoardError(f"save your USAJOBS {missing} in Settings → USAJOBS first; nothing was sent")
    # The HTTP library quotes a header it refuses in its error text, so a value that is no header
    # is stopped here, without being shown.
    if not re.fullmatch(r"[\x21-\x7e]+", key):
        raise BoardError("the USAJOBS API key has a space or a character no key has (Settings → USAJOBS)")
    if not re.fullmatch(r"[\x21-\x7e]+@[\x21-\x7e]+", email):
        raise BoardError("the USAJOBS email is not an email address (Settings → USAJOBS)")
    return key, email


def _client(key: str, email: str) -> httpx.AsyncClient:
    """Its own client: the shared one follows redirects, and httpx would send a header it does not
    know as a credential along to wherever one points."""
    return httpx.AsyncClient(timeout=httpx.Timeout(30), follow_redirects=False,
                             headers={"User-Agent": email, "Authorization-Key": key,
                                      "Accept": "application/json"})


# ── the request ──────────────────────────────────────────────────────────────

def _params(search: Search, size: int) -> dict:
    options = options_of(search)
    params = {"ResultsPerPage": size}
    if term_of(search):
        params["Keyword"] = term_of(search)
    for name, param in (("series", "JobCategoryCode"), ("hiring_paths", "HiringPath"),
                        ("clearances", "SecurityClearanceRequired")):
        if options.get(name):
            params[param] = ";".join(options[name])
    for name, param in _UNVERIFIED.items():
        value = options.get(name)
        if value:
            params[param] = ";".join(value) if isinstance(value, list) else value
    if (search.location or "").strip():
        params[_UNVERIFIED_LOCATION] = search.location.strip()
    return params


async def _page(client: httpx.AsyncClient, params: dict, waiting_key: str) -> dict:
    """One page's SearchResult, or BoardError in words that hold no header, URL or search term."""
    try:
        resp = await client.get(API_URL, params=params)
    except httpx.HTTPError as e:
        raise BoardError(f"USAJOBS could not be reached ({type(e).__name__})") from None
    status = resp.status_code
    if status in (401, 403):
        # The key is wrong, and stays wrong until the user changes it: no cooldown.
        raise BoardError(f"USAJOBS refused the API key (HTTP {status}): check the key, and that the email is the "
                         "one it was requested with (Settings → USAJOBS)")
    if status == 429:
        until = cooldown.refused(waiting_key, status, resp.headers.get("Retry-After"),
                                 served=params["Page"] > 1)
        raise BoardError("USAJOBS asked to slow down (HTTP 429)"
                         + (f"; it is not asked again before {until.strftime('%Y-%m-%d %H:%M UTC')}" if until else ""))
    if 300 <= status < 400:
        raise BoardError(f"USAJOBS answered with a redirect (HTTP {status}), which is not followed so the key "
                         "goes nowhere else")
    if status >= 500:
        raise BoardError(f"USAJOBS has a problem on its side (HTTP {status}); the next run tries again")
    if status >= 400:
        raise BoardError(f"USAJOBS did not accept this search (HTTP {status}); check its codes and filters")
    try:
        result = resp.json()["SearchResult"]
        if not isinstance(result["SearchResultItems"], (list, type(None))):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise BoardError("USAJOBS sent an answer that could not be read") from None
    return result


def _page_count(result: dict) -> Optional[int]:
    n = _number(_dict(result.get("UserArea")).get("NumberOfPages"))
    return int(n) if n else None


async def _list(_shared_client: httpx.AsyncClient, search: Search, limit: int) -> list:
    waiting_key = cooldown.own_key(KEY, search)
    waiting = cooldown.waiting([waiting_key]).get(waiting_key)
    if waiting:     # a run checks this before it starts; a Test comes straight here
        raise BoardError(f"USAJOBS was not asked: {cooldown.cooldown_text(waiting)}")
    key, email = _credentials()
    size = min(PAGE_SIZE, limit)
    params = _params(search, size)
    rows, ids, unreadable = [], set(), 0
    async with _client(key, email) as client:
        for page in range(1, MAX_PAGES + 1):
            if page > 1:
                await asyncio.sleep(PAGE_PAUSE_SECONDS)
            try:
                result = await _page(client, dict(params, Page=page), waiting_key)
            except BoardError as e:
                if not rows:
                    raise
                raise PartialListing(f"{e}. The {len(rows)} announcements read before that were kept", rows) from None
            items = result.get("SearchResultItems") or []
            before = len(ids)
            for item in items:
                row = _row(item)
                if row is None:
                    unreadable += 1
                elif row["ref"] not in ids:
                    ids.add(row["ref"])
                    rows.append(row)
            pages = _page_count(result)
            # The page count ends the paging when it is given, else a short page does. A page with
            # nothing new means `Page` was not understood: asking on would only repeat it.
            if (len(rows) >= limit or len(ids) == before
                    or (page >= pages if pages else len(items) < size)):
                break
    cooldown.answered(waiting_key)
    if unreadable:
        logger.warning("USAJOBS: %d results had no title or no announcement link and were left out", unreadable)
    return rows[:limit]


# ── one announcement ─────────────────────────────────────────────────────────

def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _text(v) -> str:
    """Any field as plain text: a string, a number, a list of them, or objects with a Name."""
    if v is None or isinstance(v, bool):
        return ""
    if isinstance(v, str):
        return html_to_text(v).strip()
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, dict):
        return _text(v.get("Name") or v.get("Value"))
    if isinstance(v, list):
        return "\n".join(t for t in (_text(x) for x in v) if t)
    return ""


def _line(v) -> str:
    return " ".join(_text(v).split())


def _list_of(v) -> list:
    return v if isinstance(v, list) else [] if v in (None, "") else [v]


def _names(v) -> str:
    return ", ".join(dict.fromkeys(n for n in map(_line, _list_of(v)) if n))


def _link(v) -> Optional[str]:
    """An https link without the port USAJOBS writes into its own (":443")."""
    v = _line(_list_of(v)[:1])
    try:
        parts = urlsplit(v)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
            return None
        if parts.port in (80, 443):
            parts = parts._replace(netloc=parts.hostname)
    except ValueError:
        return None
    return parts._replace(scheme="https").geturl()


def _announcement_link(v) -> Optional[str]:
    """PositionURI, when it is on usajobs.gov: one spelling, without its query."""
    link = _link(v)
    if not link:
        return None
    parts = urlsplit(link)
    host = parts.hostname or ""
    if host != "usajobs.gov" and not host.endswith(".usajobs.gov"):
        return None
    return parts._replace(query="", fragment="").geturl()


def _when(v, closing: bool = False) -> Optional[datetime]:
    """A date of the announcement as UTC. The source gives no time zone. Announcements open and
    close on Eastern time (a published guide says 11:59 pm Eastern; the API reference was not
    seen to), so a time without a zone is read as Eastern, and a closing day alone as its end."""
    raw = _line(v)
    try:
        when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        if closing and when.time() == time(0):
            when = datetime.combine(when.date(), time(23, 59))
        when = when.replace(tzinfo=EASTERN)
    try:
        return when.astimezone(timezone.utc)
    except (OverflowError, ValueError):
        return None


def _pay(descriptor: dict) -> tuple:
    """(facts, line): the first pay range with an amount. Federal pay is in US dollars."""
    for entry in _list_of(descriptor.get("PositionRemuneration")):
        entry = _dict(entry)
        low, high = _number(entry.get("MinimumRange")), _number(entry.get("MaximumRange"))
        if not (low or high):
            continue
        code = _line(entry.get("RateIntervalCode")) or _line(entry.get("Description"))
        period = _PERIODS.get(code.upper()) or normalize_period(code)
        amounts = " to ".join(f"${n:,.2f}".removesuffix(".00") for n in dict.fromkeys((low, high)) if n)
        per = f" per {period}" if period else f" ({code})" if code else " (period not given)"
        return ({"pay_min": low, "pay_max": high, "pay_currency": "USD", "pay_period": period},
                f"{amounts}{per} (the range announced, not an offer)")
    return {}, ""


def _grade(descriptor: dict, details: dict) -> str:
    plan = _line([_dict(g).get("Code") for g in _list_of(descriptor.get("JobGrade"))][:1])
    low, high = _line(details.get("LowGrade")), _line(details.get("HighGrade"))
    if not (low or high):
        return plan
    grades = " to ".join(f"{plan}-{g}" if plan else g for g in dict.fromkeys((low, high)) if g)
    return f"{grades} (the range announced; the grade offered depends on what the agency verifies)"


def _hiring_paths(details: dict) -> str:
    """The paths the announcement names; one whose code is not documented stays a code."""
    codes = filter(None, map(_line, _list_of(details.get("HiringPath"))))
    return ", ".join(dict.fromkeys(HIRING_PATHS.get(c.lower(), c) for c in codes))


def _clearance(details: dict) -> str:
    """As the source states it; a bare code gets its documented name, else stays a code."""
    said = _line(details.get("SecurityClearance"))
    if said in CLEARANCES:
        return CLEARANCES[said]
    return f"USAJOBS code {said}" if said.isdigit() else said


def _places(descriptor: dict) -> tuple:
    """(location text, every place): the named places, else the display line ("Multiple Locations"
    names none)."""
    names = list(dict.fromkeys(n for n in (
        _line(_dict(p).get("LocationName") or _dict(p).get("CityName"))
        for p in _list_of(descriptor.get("PositionLocation"))) if n))
    display = _line(descriptor.get("PositionLocationDisplay"))
    return "; ".join(names[:5]) or display, names


def _is_remote(details: dict, location: str) -> bool:
    flag = details.get("RemoteIndicator")
    return flag is True or str(flag).strip().lower() == "true" or "(remote job)" in location.lower()


# Heading in the description, and the field it holds.
_SECTIONS = (("Summary", "JobSummary"), ("Duties", "MajorDuties"), ("Key requirements", "KeyRequirements"),
             ("Qualifications", None), ("Requirements", "Requirements"), ("Education", "Education"),
             ("Required documents", "RequiredDocuments"), ("How to apply", "HowToApply"),
             ("Benefits", "Benefits"), ("Other information", "OtherInformation"))


def _day(when: Optional[datetime]) -> str:
    return when.astimezone(EASTERN).date().isoformat() if when else ""


def _description(descriptor: dict, details: dict, facts: dict) -> str:
    """The announcement's own texts under a block of its stated facts, so that the reader, the
    scoring and the evidence lines quote the source and what it left out is said."""
    series = ", ".join(" ".join(filter(None, (_line(_dict(c).get("Code")), _line(_dict(c).get("Name")))))
                       for c in _list_of(descriptor.get("JobCategory")))
    agency = ", ".join(dict.fromkeys(filter(None, (_line(descriptor.get("OrganizationName")),
                                                   _line(descriptor.get("DepartmentName"))))))
    paths, clearance = _hiring_paths(details), _clearance(details)
    may_apply = _names(details.get("WhoMayApply"))
    lines = [
        ("Announcement number", facts["number"]),
        ("USAJOBS control number", facts["id"]),
        ("Agency", agency),
        ("Occupational series", series),
        ("Grade", _grade(descriptor, details)),
        ("Pay", facts["pay_line"]),
        ("Work schedule", _names(descriptor.get("PositionSchedule"))),
        ("Appointment", _names(descriptor.get("PositionOfferingType"))),
        ("Places", "; ".join(facts["places"][:20]) if len(facts["places"]) > 1 else ""),
        ("Opens", _day(facts["opens"])),
        ("Closes", f"{_day(facts['closes'])} (USAJOBS dates are Eastern Time)" if facts["closes"] else ""),
        ("Hiring paths (who may apply)", paths),
        ("Eligibility stated", may_apply),
        ("Security clearance required", clearance),
        ("Application link", facts["apply"] or ""),
    ]
    out = ["USAJOBS announcement facts"] + [f"{name}: {value}" for name, value in lines if value]
    missing = [what for what, value in (("hiring paths", paths or may_apply), ("clearance level", clearance),
                                        ("closing date", facts["closes"]), ("pay", facts["pay_line"])) if not value]
    if missing:
        out.append(f"Not given in the search result, see the announcement: {', '.join(missing)}")
    out.append("The agency decides who is eligible and qualified, and at which grade and pay.")
    blocks = ["\n".join(out)]
    for heading, field in _SECTIONS:
        text = _text(descriptor.get("QualificationSummary") if field is None else details.get(field))
        if text:
            blocks.append(f"{heading}\n{text}")
    return "\n\n".join(blocks)


def _row(item) -> Optional[dict]:
    """One result as a listing row, or None when it has no title or no announcement link."""
    item = _dict(item)
    d = _dict(item.get("MatchedObjectDescriptor"))
    details = _dict(_dict(d.get("UserArea")).get("Details"))
    title, url = _line(d.get("PositionTitle")), _announcement_link(d.get("PositionURI"))
    if not title or not url:
        return None
    number = _line(d.get("PositionID"))
    location, places = _places(d)
    pay, pay_line = _pay(d)
    opens = _when(d.get("PublicationStartDate") or d.get("PositionStartDate"))
    closes = _when(d.get("ApplicationCloseDate") or d.get("PositionEndDate"), closing=True)
    identity = _line(item.get("MatchedObjectId"))
    facts = {"id": identity, "number": number, "places": places, "opens": opens, "closes": closes,
             "pay_line": pay_line, "apply": _link(d.get("ApplyURI"))}
    remote = _is_remote(details, location)
    if remote and (not places or "anywhere" in location.lower()):
        location = "Remote, United States"
    yearly = "ANNUAL" if pay.get("pay_period") == "year" else None
    salary = annual_usd(pay.get("pay_min") or pay.get("pay_max"), pay.get("pay_max"), yearly, "USD")
    return make_row(
        title=title,
        # The agency is the employer. When it is not given the employer is unknown, not "USAJOBS".
        company=_line(d.get("OrganizationName")) or _line(d.get("DepartmentName")),
        url=url, location=location, description=_description(d, details, facts),
        salary_min=salary[0], salary_max=salary[1], arrangement=REMOTE if remote else None,
        posted=opens.isoformat() if opens else None, ref=identity or url,
        # PositionID is the agency's own announcement number. Two announcements with one text (one
        # for the public, one for federal employees) are applied to separately, and different
        # numbers keep them apart (posting_links.distinct_requisitions).
        facts={**pay, "requisition_id": number or None, "closes_at": closes,
               "employment_type": [_line(s) for s in _list_of(d.get("PositionSchedule"))]})


def _contradicts(row: dict, search: Search) -> Optional[str]:
    """What the parameters nobody could verify may have let through: a row is dropped only for
    what it states itself; a row that says nothing stays."""
    options = options_of(search)
    days, posted = options.get("posted_within_days"), row.get("posted")
    if days and posted and datetime.fromisoformat(posted) < datetime.now(timezone.utc) - timedelta(days=days + 1):
        return f"Posted more than {days} days ago"
    low, high = row.get("salary_min"), row.get("salary_max")
    if options.get("pay_min") and high and high < options["pay_min"]:
        return f"Pay range ends at ${high:,}, below ${options['pay_min']:,}"
    if options.get("pay_max") and low and low > options["pay_max"]:
        return f"Pay range starts at ${low:,}, above ${options['pay_max']:,}"
    return None


BOARDS = {KEY: Board("USAJOBS", _list, check=_contradicts, own_age=True)}


async def run(search: Search) -> dict:
    return await job_boards.run(search, BOARDS)


async def preview(search: Search, db) -> dict:
    out = await job_boards.preview(search, db, BOARDS)
    out["config"]["source_options"] = options_of(search)
    return out
