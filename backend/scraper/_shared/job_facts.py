"""Facts a source states about a posting, stored as stated and never guessed.

`apply_job_facts(job, facts)` fills the job's empty fact columns from a source's structured
fields. An unknown value is left NULL: nothing here is inferred from silence. `salary_min` /
`salary_max` stay what they were, yearly USD only (salary_extractor.py); `pay_*` also holds
hourly, monthly or foreign pay, in its own unit.

`derive_facts(job)` adds what the posting's link and text say (the requisition number in a Workday
link; pay, clearance and benefits with the sentence that says so, analyzer/posting_facts.py). It
runs in a before_flush listener beside posting_links and country_filter, so every source, a job
added by hand and the extension are covered without each one calling it.

facts keys, all optional:
    pay_min, pay_max    numbers, in `pay_currency` per `pay_period`
    pay_currency        ISO 4217 code
    pay_period          year | month | week | day | hour (JobSpy's "yearly", "hourly" are read too)
    pay_text            a salary line as the source prints it ("$45 - $60 an hour"), read when no
                        pay_min / pay_max is given, with the job's own country
    employment_type     a name or a list of names ("Full-time", ["contract"])
    posted_at, closes_at   datetime, date, ISO text, or an age such as "3 days ago"
    requisition_id      the employer's own requisition number, only when the source names one
"""
import logging
import math
import re
from datetime import date, datetime, timedelta, timezone
from typing import Optional

logger = logging.getLogger("jobnavigator.job_facts")

# salary_source values that mean the source or the text gave the figure; "lca_estimate" does not.
POSTED_SALARY_SOURCES = ("posting", "levels_fyi")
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


_AGO = re.compile(r"(?:posted\s+)?(\d{1,3}|an?)\s*(minute|min|hour|hr|day|week|m|h|d|w)s?\s+ago", re.I)
_AGO_HOURS = {"m": 1 / 60, "h": 1, "d": 24, "w": 168}


def _from_age(text: str) -> Optional[datetime]:
    """"3 days ago", "Today", "Yesterday" as a time. An open-ended or coarse age ("30+ days ago",
    "2 months ago") is not a date."""
    text = " ".join(text.split()).lower()
    if text in ("today", "just now", "just posted", "new"):
        hours = 0
    elif text == "yesterday":
        hours = 24
    else:
        m = _AGO.fullmatch(text)
        if not m:
            return None
        hours = (1 if m.group(1).startswith("a") else int(m.group(1))) * _AGO_HOURS[m.group(2)[0]]
    return datetime.now(timezone.utc) - timedelta(hours=hours)


def to_datetime(v) -> Optional[datetime]:
    """An aware UTC datetime, or None. A bare date is that day at 00:00 UTC."""
    if v is None or v == "":
        return None
    if isinstance(v, str):
        aged = _from_age(v)
        if aged is not None:
            return aged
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


def ld_facts(ld: dict) -> dict:
    """The facts a schema.org JobPosting states."""
    if not isinstance(ld, dict):
        return {}
    salary = ld.get("baseSalary")
    salary = salary if isinstance(salary, dict) else {}
    value = salary.get("value")
    value = value if isinstance(value, dict) else {"value": value}
    exact = value.get("value")
    return {"posted_at": ld.get("datePosted"), "closes_at": ld.get("validThrough"),
            "employment_type": ld.get("employmentType"),
            "pay_min": value.get("minValue") or exact, "pay_max": value.get("maxValue") or exact,
            "pay_currency": salary.get("currency") or value.get("currency"),
            "pay_period": value.get("unitText") or salary.get("unitText")}


def _pay_of(job) -> tuple:
    return job.pay_min, job.pay_max, job.pay_currency, job.pay_period


def _pay_read_from_text(job, description=None) -> bool:
    """True when the stored pay is what the description says, not what a source stated."""
    text = job.description if description is None else description
    if not text:
        return False
    return _pay_of(job) == _pay_tuple(_text_pay(job, text))


def _pay_tuple(pay: Optional[dict]) -> tuple:
    pay = pay or {}
    return pay.get("pay_min"), pay.get("pay_max"), pay.get("pay_currency"), pay.get("pay_period")


def apply_job_facts(job, facts: dict) -> bool:
    """Fill the job's empty fact columns from `facts`; True when something changed. A stored
    fact is kept, except a closing date, which an employer moves (the newest one wins), and pay
    that was only read out of the description, which a source's own field replaces."""
    facts = facts or {}
    changed = False

    def fill(column, value):
        nonlocal changed
        if value is not None and getattr(job, column) is None:
            setattr(job, column, value)
            changed = True

    low, high = _number(facts.get("pay_min")), _number(facts.get("pay_max"))
    if not (low or high) and facts.get("pay_text"):
        from backend.analyzer.posting_facts import read_pay
        facts = {**facts, **(read_pay(f"Salary: {facts['pay_text']}", job.loc_country) or {})}
        low, high = facts.get("pay_min"), facts.get("pay_max")
    if low or high:
        if low and high and low > high:
            low, high = high, low
        # One statement of pay: amount, unit and currency go in together or not at all, so an
        # amount never picks up another source's unit. An unknown unit stays unknown.
        stated = (low, high, normalize_currency(facts.get("pay_currency")),
                  normalize_period(facts.get("pay_period")))
        if stated != _pay_of(job) and ((job.pay_min is None and job.pay_max is None)
                                       or _pay_read_from_text(job)):
            job.pay_min, job.pay_max, job.pay_currency, job.pay_period = stated
            changed = True
    fill("employment_type", normalize_employment(facts.get("employment_type")))
    fill("posted_at", to_datetime(facts.get("posted_at")))
    fill("requisition_id", _text(facts.get("requisition_id"), 120))
    closes = to_datetime(facts.get("closes_at"))
    if closes is not None and to_datetime(job.closes_at) != closes:
        job.closes_at = closes
        changed = True
    return changed


# ── facts read from the link and the text ────────────────────────────────────

def requisition_of(job) -> Optional[str]:
    """The requisition number the job names: a source's own field, else the one in its link."""
    from backend.scraper._shared.postings import requisition_of_key
    return getattr(job, "requisition_id", None) or requisition_of_key(getattr(job, "posting_key", None))


def _text_pay(job, description) -> Optional[dict]:
    from backend.analyzer.posting_facts import read_pay
    return read_pay(description, job.loc_country)


def derived_values(job, description) -> dict:
    """{column: value} that the job's link and `description` give for the fact columns `job` leaves
    empty. `job` may be a row of columns; nothing is written."""
    from backend.analyzer.posting_facts import plain_text, read_benefits, read_clearance
    description = plain_text(description) if description else None
    out: dict = {}
    if job.requisition_id is None:
        requisition = requisition_of(job)
        if requisition:
            out["requisition_id"] = requisition[:120]
    if job.pay_min is None and job.pay_max is None:
        pay = _pay_tuple(_text_pay(job, description) if description else None)
        salary = ((job.salary_min, job.salary_max)
                  if job.salary_source in POSTED_SALARY_SOURCES else (None, None))
        if any(salary) and not (pay[3] == "year" and {pay[0], pay[1]} - {None} <= set(salary)):
            # The yearly figure came from the source's own field, which this text does not repeat.
            # It stands (the API serves it as the pay), and the pay columns stay open for a source
            # that states the currency and period too.
            pay = _pay_tuple(None)
        if pay[0] or pay[1]:
            out.update(zip(("pay_min", "pay_max", "pay_currency", "pay_period"), pay))
    if description:
        if job.clearance is None:
            clearance = read_clearance(description)
            if clearance:
                out["clearance"], out["clearance_evidence"] = clearance["level"], clearance["evidence"]
        if job.benefits_evidence is None:
            benefits = read_benefits(description)
            if benefits:
                out["benefits_evidence"] = benefits
    return out


def _forget_old_text(job, old: str) -> None:
    """Empty the facts that were read out of the previous description; a source's own stay."""
    from backend.analyzer.posting_facts import read_benefits, read_clearance
    if _pay_read_from_text(job, old):
        job.pay_min = job.pay_max = job.pay_currency = job.pay_period = None
    if job.clearance is not None:
        was = read_clearance(old)
        if was and (was["level"], was["evidence"]) == (job.clearance, job.clearance_evidence):
            job.clearance = job.clearance_evidence = None
    if job.benefits_evidence is not None and job.benefits_evidence == read_benefits(old):
        job.benefits_evidence = None


def derive_facts(job, old_description=None) -> None:
    """Fill the job's empty fact columns from its link and text; `old_description` is the text it
    replaces, whose facts go first."""
    if old_description:
        _forget_old_text(job, old_description)
    for column, value in derived_values(job, job.description).items():
        setattr(job, column, value)


def derive_job_facts(session, flush_context=None, instances=None) -> None:
    """before_flush: read the facts of every new job, and of a stored one whose text or posting
    key just changed (a description fetched later, an employer link found later)."""
    from sqlalchemy import inspect

    from backend.models.db import Job

    todo = [(o, None) for o in session.new if isinstance(o, Job)]
    for o in session.dirty:
        if not isinstance(o, Job):
            continue
        attrs = inspect(o).attrs
        text = attrs.description.history
        if text.added or attrs.posting_key.history.added:
            todo.append((o, text.deleted[0] if text.added and text.deleted else None))
    if not todo:
        return
    with session.no_autoflush:
        for job, old in todo:
            try:
                derive_facts(job, old)
            except Exception as e:  # a fact is a convenience: it must never stop a job from being stored
                logger.warning("Posting facts skipped for job %s: %s", job.id, type(e).__name__)


def install_job_facts() -> None:
    from sqlalchemy import event
    from sqlalchemy.orm import Session
    event.listen(Session, "before_flush", derive_job_facts)
