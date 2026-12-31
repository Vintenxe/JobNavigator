"""Facts a source states about a posting, stored as stated and never guessed.

`apply_job_facts(job, facts)` fills the job's empty fact columns from a source's structured
fields. An unknown value is left NULL: nothing here is inferred from silence. `salary_min` /
`salary_max` stay what they were, yearly USD only (salary_extractor.py); `pay_*` also holds
hourly, monthly or foreign pay, in its own unit.

facts keys, all optional:
    pay_min, pay_max    numbers, in `pay_currency` per `pay_period`
    pay_currency        ISO 4217 code
    pay_period          year | month | week | day | hour (JobSpy's "yearly", "hourly" are read too)
    employment_type     a name or a list of names ("Full-time", ["contract"])
    posted_at, closes_at   datetime, date, or ISO text
    requisition_id      the employer's own requisition number, only when the source names one
"""
import math
import re
from datetime import date, datetime, timezone
from typing import Optional

PERIODS = {
    "year": "year", "yearly": "year", "annual": "year", "annually": "year", "yr": "year",
    "month": "month", "monthly": "month", "mo": "month",
    "week": "week", "weekly": "week", "wk": "week",
    "day": "day", "daily": "day",
    "hour": "hour", "hourly": "hour", "hr": "hour",
}
EMPLOYMENT_TYPES = {
    "fulltime": "fulltime", "permanent": "fulltime", "regular": "fulltime",
    "parttime": "parttime",
    "contract": "contract", "contractor": "contract", "contracttohire": "contract",
    "temporary": "temporary", "temp": "temporary", "seasonal": "temporary",
    "internship": "internship", "intern": "internship",
    "perdiem": "perdiem",
}
_MAX_PAY = 1e9


def _number(v) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    try:
        n = float(str(v).replace(",", "")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) and 0 < n < _MAX_PAY else None


def normalize_period(v) -> Optional[str]:
    return PERIODS.get(re.sub(r"[^a-z]", "", str(v or "").lower().removeprefix("per ")))


def normalize_currency(v) -> Optional[str]:
    code = str(v or "").strip().upper()
    return code if re.fullmatch(r"[A-Z]{3}", code) else None


def normalize_employment(v) -> Optional[str]:
    """"contract,fulltime" for the known types named by `v` (sorted, no repeats), or None."""
    if v is None:
        return None
    items = v if isinstance(v, (list, tuple, set)) else re.split(r"[,/|;]", str(v))
    found = {EMPLOYMENT_TYPES.get(re.sub(r"[^a-z]", "", str(getattr(i, "value", i)).lower())) for i in items}
    return ",".join(sorted(found - {None})) or None


def to_datetime(v) -> Optional[datetime]:
    """An aware UTC datetime, or None. A bare date is that day at 00:00 UTC."""
    if v is None or v == "":
        return None
    if isinstance(v, str):
        try:
            v = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    if isinstance(v, datetime):
        try:
            if v != v:      # pandas NaT
                return None
            return v.astimezone(timezone.utc) if v.tzinfo else v.replace(tzinfo=timezone.utc)
        except (ValueError, OverflowError):
            return None
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day, tzinfo=timezone.utc)
    return None


def _text(v, limit) -> Optional[str]:
    s = " ".join(str(v).split()) if v is not None else ""
    return s[:limit] if s and s.lower() not in ("nan", "none", "null") else None


def apply_job_facts(job, facts: dict) -> bool:
    """Fill the job's empty fact columns from `facts`; True when something changed. A stored
    fact is kept, except a closing date, which an employer moves: the newest one wins."""
    facts = facts or {}
    changed = False

    def fill(column, value):
        nonlocal changed
        if value is not None and getattr(job, column) is None:
            setattr(job, column, value)
            changed = True

    low, high = _number(facts.get("pay_min")), _number(facts.get("pay_max"))
    if (low or high) and job.pay_min is None and job.pay_max is None:
        if low and high and low > high:
            low, high = high, low
        # One statement of pay: amount, unit and currency go in together or not at all, so an
        # amount never picks up another source's unit. An unknown unit stays unknown.
        job.pay_min, job.pay_max = low, high
        job.pay_currency = normalize_currency(facts.get("pay_currency"))
        job.pay_period = normalize_period(facts.get("pay_period"))
        changed = True
    fill("employment_type", normalize_employment(facts.get("employment_type")))
    fill("posted_at", to_datetime(facts.get("posted_at")))
    fill("requisition_id", _text(facts.get("requisition_id"), 120))
    closes = to_datetime(facts.get("closes_at"))
    if closes is not None and to_datetime(job.closes_at) != closes:
        job.closes_at = closes
        changed = True
    return changed
