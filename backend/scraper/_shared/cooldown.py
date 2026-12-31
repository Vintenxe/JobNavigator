"""Leave a board alone after it refused us.

A 429 or 403 used to be written on the run and forgotten: the next tick, the next term or the
next account's search asked again. A refusal is now kept per board, install-wide (a board
without a login sees one client, this server), and every search skips that board until it ends.
Nothing here tries to get around a block; it only waits.

- `refused(source, status, retry_after)` starts or extends a cooldown. A Retry-After the board
  sent is honored as it is, up to MAX_HONORED; without one the wait starts at the default and
  doubles with each refusal in a row, up to MAX_BACKOFF.
- `refused_by(source, response)` reads the status and the header off a response and does the same.
- `cooling(sources)` says which of them are waiting; `answered(source)` ends the row of refusals.

A source that each account asks with its own login or key (`SearchMode.own_login`) refuses that
account, not this server: its key is `own_key(source, search)`, so the other accounts go on.

Rows hold a board key, a time and a status text: no account name, URL or search term.
"""
import hashlib
import logging
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Iterable, Optional

logger = logging.getLogger("jobnavigator.cooldown")

DEFAULT_WAIT = {429: timedelta(hours=1), 403: timedelta(hours=6)}
MAX_BACKOFF = timedelta(hours=24)
MAX_HONORED = timedelta(days=7)      # a longer Retry-After is taken as this
REFUSALS = tuple(DEFAULT_WAIT)


def _utc(ts: Optional[datetime]) -> Optional[datetime]:
    return ts.replace(tzinfo=timezone.utc) if ts is not None and ts.tzinfo is None else ts


def parse_retry_after(value, now: Optional[datetime] = None) -> Optional[timedelta]:
    """A Retry-After header (seconds or an HTTP date) as a wait, or None."""
    if value is None or str(value).strip() == "":
        return None
    raw = str(value).strip()
    try:
        return max(timedelta(0), timedelta(seconds=float(raw)))
    except (ValueError, OverflowError):
        pass
    try:
        until = _utc(parsedate_to_datetime(raw))
    except (TypeError, ValueError):
        return None
    return max(timedelta(0), until - (now or datetime.now(timezone.utc)))


def own_key(source: str, search=None) -> str:
    """The key of `source` for one account alone: the search's, else the current one. The account
    is a short hash, enough to tell the rows apart and nothing to read."""
    from backend.accounts.context import current_account
    account = getattr(search, "account_id", None) or current_account.get()
    return f"{source}:{hashlib.sha256(str(account).encode()).hexdigest()[:12]}" if account else source


def _retry_after_of(response) -> Optional[str]:
    headers = getattr(response, "headers", None) or {}
    return headers.get("Retry-After") or headers.get("retry-after")   # a plain dict knows one spelling


def waits_longer(response, seconds: float) -> bool:
    """The response asks for a longer wait than `seconds`: trying again after those is no use."""
    wait = parse_retry_after(_retry_after_of(response))
    return wait is not None and wait.total_seconds() > seconds


def refused_by(source: str, response, served: bool = False) -> bool:
    """`refused()` for an HTTP response; True when it was a refusal."""
    status = getattr(response, "status_code", None) or getattr(response, "status", None)
    if status not in REFUSALS:
        return False
    refused(source, status, _retry_after_of(response), served=served)
    return True


def refused(source: str, status: int, retry_after=None, now: Optional[datetime] = None,
            served: bool = False) -> Optional[datetime]:
    """Record that `source` answered `status`; returns when it may be asked again. Any other
    status starts no cooldown. In its own short session, so a failed run still remembers it.
    `served`: it delivered results in the same run first, so this is no refusal in a row."""
    from backend.models.db import SessionLocal, SourceCooldown
    if status not in REFUSALS:
        return None
    now = now or datetime.now(timezone.utc)
    db = SessionLocal()
    try:
        row = db.get(SourceCooldown, source)
        hits = (row.hits if row is not None and not served else 0) + 1
        wait = parse_retry_after(retry_after, now)
        if wait is not None:
            wait = min(wait, MAX_HONORED)
        else:
            wait = min(DEFAULT_WAIT[status] * (2 ** min(hits - 1, 10)), MAX_BACKOFF)
        until = now + wait
        if row is None:
            row = SourceCooldown(source=source)
            db.add(row)
        elif _utc(row.until) and _utc(row.until) > until:
            until = _utc(row.until)          # never shorten a wait already promised
        row.until, row.hits, row.reason = until, hits, f"HTTP {status}"
        db.commit()
        logger.warning("%s answered HTTP %s: not asked again before %s", source, status,
                       until.strftime("%Y-%m-%d %H:%M UTC"))
        return until
    except Exception as e:      # a cooldown that cannot be stored must not lose the run's results
        db.rollback()
        logger.warning("Could not store the cooldown of %s: %s", source, type(e).__name__)
        return None
    finally:
        db.close()


def answered(source: str) -> None:
    """`source` served a request: the next refusal starts from the first wait again."""
    from backend.models.db import SessionLocal, SourceCooldown
    db = SessionLocal()
    try:
        row = db.get(SourceCooldown, source)
        if row is not None and _utc(row.until) <= datetime.now(timezone.utc):
            db.delete(row)
            db.commit()
    except Exception as e:
        db.rollback()
        logger.debug("Could not clear the cooldown of %s: %s", source, type(e).__name__)
    finally:
        db.close()


def cooling(sources: Optional[Iterable[str]] = None, now: Optional[datetime] = None) -> dict:
    """{source: {"until": datetime, "reason": text, "hits": n}} for the boards still waiting
    (all of them when `sources` is None)."""
    from backend.models.db import SessionLocal, SourceCooldown
    now = now or datetime.now(timezone.utc)
    db = SessionLocal()
    try:
        q = db.query(SourceCooldown)
        if sources is not None:
            wanted = list(sources)
            if not wanted:
                return {}
            q = q.filter(SourceCooldown.source.in_(wanted))
        return {r.source: {"until": _utc(r.until), "reason": r.reason, "hits": r.hits}
                for r in q.all() if _utc(r.until) > now}
    finally:
        db.close()


def waiting(sources: Optional[Iterable[str]]) -> dict:
    """`cooling()` for a run: a store that cannot be read holds no run back."""
    try:
        return cooling(sources)
    except Exception as e:
        logger.warning("Could not read the board cooldowns: %s", type(e).__name__)
        return {}


def cooldown_text(entry: dict) -> str:
    """"waiting until 2027-01-01 14:00 UTC after HTTP 429" for a run's per-board outcome."""
    return f"waiting until {entry['until'].strftime('%Y-%m-%d %H:%M UTC')} after {entry.get('reason') or 'a refusal'}"
