"""Which searches and terms found a job, kept for new and already-stored jobs alike.

A source used to skip a posting it had stored before, so a job three terms or two boards
return named only the first, and a job one search's filters had dropped stayed hidden from a
second search that wants it. Every ingest now reports what it saw, once per run:

    note_sightings(db, [Seen(external_id=..., source=..., query=..., url=...)], search=search)

It writes one `job_sightings` row per (search, board, term), or moves the existing row's
last_seen_at; fills facts the stored job lacks (job_facts.py); and returns a job that was
stored as ignored by ANOTHER search's filters to the feed when this search keeps it. It never
touches a job's status otherwise, nor saved, seen, scores, applications or attachments.

Call it after the run's new jobs are flushed and just before the commit: it only reads and
writes the database, so no lock is held across a network call (S2-01). Every query names the
current account through the scoping listener; a posting stored by another account is unknown here.
"""
import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterable, Optional

from sqlalchemy.exc import IntegrityError

logger = logging.getLogger("jobnavigator.sightings")

FILTER = "filter"      # Job.ignored_reason: one search's own title / company filters
_CHUNK = 400


@dataclass
class Seen:
    """One posting one query returned."""
    external_id: str
    source: str                           # as jobs.source ("jobspy_indeed")
    query: Optional[str] = None           # the term's own text; None for a one-term search
    url: Optional[str] = None
    source_job_id: Optional[str] = None
    facts: dict = field(default_factory=dict)   # job_facts.apply_job_facts
    kept: bool = True                     # passed this search's filters


def origin_key(search_id, source, query) -> str:
    """The identity of one (search, board, term), stable across runs."""
    parts = "\x1f".join((str(search_id or ""), str(source or ""),
                         " ".join(str(query or "").split()).lower()))
    return hashlib.sha256(parts.encode("utf-8")).hexdigest()


def _chunks(items: list):
    for i in range(0, len(items), _CHUNK):
        yield items[i:i + _CHUNK]


def _promote(db, job) -> None:
    """Return a job another search's filters dropped to the feed, as a posting that just arrived."""
    from backend.scraper._shared.dedup import make_content_hash
    from backend.scraper._shared.posting_links import key_of, relink
    job.status = "new"
    job.ignored_reason = None
    job.seen = False
    # A filtered row is stored without its cross-source key (mark_ignored); give it one, then let
    # the posting rules decide whether it repeats a job the feed already has.
    job.content_hash = job.content_hash or make_content_hash(job.company or "", job.title or "")
    job.posting_key = job.posting_key or key_of(job)
    relink(db, job)


def note_sightings(db, seen: Iterable[Seen], search=None, search_id=None) -> dict:
    """Record what a run saw. Returns {"sighted", "filled", "promoted"} and leaves the commit
    to the caller. Postings that are not stored in this account are skipped."""
    sid = search_id if search_id is not None else getattr(search, "id", None)
    by_ext: dict = {}
    for s in seen:
        if s.external_id:
            by_ext.setdefault(s.external_id, []).append(s)
    counts = {"sighted": 0, "filled": 0, "promoted": 0}
    for ext_ids in _chunks(list(by_ext)):
        for attempt in (1, 2):
            try:
                with db.begin_nested():
                    done = _note_chunk(db, {e: by_ext[e] for e in ext_ids}, sid)
                    db.flush()
                break
            except IntegrityError:
                # Another run wrote the same sighting in between (two scrapes may run at once);
                # the second pass finds its row.
                if attempt == 2:
                    raise
        for k, n in done.items():
            counts[k] += n
    return counts


def _note_chunk(db, by_ext: dict, sid) -> dict:
    from backend.models.db import Job, JobSighting
    from backend.scraper._shared.job_facts import apply_job_facts

    counts = {"sighted": 0, "filled": 0, "promoted": 0}
    now = datetime.now(timezone.utc)
    jobs = db.query(Job).filter(Job.external_id.in_(list(by_ext))).all()
    known = {(row.job_id, row.origin_key): row for row in
             db.query(JobSighting).filter(JobSighting.job_id.in_([j.id for j in jobs])).all()} if jobs else {}
    for job in jobs:
        rows = by_ext[job.external_id]
        # One term may return a posting twice in a run: that is one sighting.
        for key, one in {origin_key(sid, s.source, s.query): s for s in rows}.items():
            row = known.get((job.id, key))
            if row is None:
                db.add(JobSighting(job_id=job.id, account_id=job.account_id, search_id=sid,
                                   origin_key=key, source=one.source, query=one.query, url=one.url,
                                   source_job_id=one.source_job_id,
                                   first_seen_at=now, last_seen_at=now))
            else:
                row.last_seen_at = now
                row.times_seen = (row.times_seen or 0) + 1
            counts["sighted"] += 1
        filled = [apply_job_facts(job, s.facts) for s in rows if s.facts]
        counts["filled"] += int(any(filled))
        if (job.status == "ignored" and job.ignored_reason == FILTER and job.search_id != sid
                and any(s.kept for s in rows)):
            _promote(db, job)
            counts["promoted"] += 1
    return counts
