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
from sqlalchemy.orm import load_only

logger = logging.getLogger("jobnavigator.sightings")

FILTER = "filter"      # Job.ignored_reason: one search's own title / company filters
_CHUNK = 400


@dataclass
class Seen:
    """One posting one query returned."""
    external_id: str
    source: str                           # as jobs.source ("jobspy_indeed")
    query: Optional[str] = None           # the term's own text; None for a source without terms
    url: Optional[str] = None
    source_job_id: Optional[str] = None
    facts: dict = field(default_factory=dict)   # job_facts.apply_job_facts
    kept: Optional[bool] = True           # passed this search's filters; None: they never ran
    # The listing's text and place, only used to fill a dropped row that returns to the feed.
    description: Optional[str] = None
    location: Optional[str] = None


def origin_key(search_id, source, query) -> str:
    """The identity of one (search, board, term), stable across runs."""
    parts = "\x1f".join((str(search_id or ""), str(source or ""),
                         " ".join(str(query or "").split()).lower()))
    return hashlib.sha256(parts.encode("utf-8")).hexdigest()


def _chunks(items: list):
    for i in range(0, len(items), _CHUNK):
        yield items[i:i + _CHUNK]


def _still_unwanted(db, job) -> Optional[str]:
    """Why a dropped job stays out whatever search finds it: the account's own body phrases or
    allowed countries, which a search's title or company filter came before. None when neither."""
    from backend.analyzer.h1b_checker import load_exclusion_phrases, scan_jd_for_h1b_flags
    from backend.scraper._shared.country_filter import allowed_countries, outside_allowed
    hit = scan_jd_for_h1b_flags(job.description or "", load_exclusion_phrases(db))
    if hit["jd_flag"]:
        job.h1b_jd_flag, job.h1b_jd_snippet = True, hit["jd_snippet"]
        return "body"
    return "country" if outside_allowed(job, allowed_countries(db)) else None


def _promote(db, job, sid, seen: list) -> bool:
    """Return a job another search's filters dropped to the feed, as a posting that just arrived.
    False when the account's own exclusions keep it out."""
    from backend.analyzer.location import apply_location_to_job
    from backend.analyzer.salary_extractor import apply_salary_to_job
    from backend.analyzer.work_arrangement import apply_arrangement_to_job
    from backend.scraper._shared.dedup import make_content_hash
    from backend.scraper._shared.posting_links import key_of, relink
    # A dropped row is often stored before its text and place were read.
    for column in ("description", "location"):
        if not getattr(job, column):
            setattr(job, column, next((v for v in (getattr(s, column) for s in seen) if v), None))
    apply_arrangement_to_job(job)
    apply_location_to_job(job)
    unwanted = _still_unwanted(db, job)
    if unwanted:
        job.ignored_reason = unwanted
        return False
    if job.salary_source is None:
        apply_salary_to_job(job)
    job.status = "new"
    job.ignored_reason = None
    job.seen = False
    # New to the feed today: it sorts, counts and is archived by the day it arrived there. The
    # sighting of the search that dropped it keeps the day it was first seen.
    job.discovered_at = datetime.now(timezone.utc)
    if sid is not None:
        job.search_id = sid      # the search that keeps it decides how it is scored
    # A filtered row is stored without its cross-source key (mark_ignored); give it one, then let
    # the posting rules decide whether it repeats a job the feed already has.
    job.content_hash = job.content_hash or make_content_hash(job.company or "", job.title or "")
    job.posting_key = job.posting_key or key_of(job)
    relink(db, job)
    return job.status == "new"


def report_sightings(db, seen: Iterable[Seen], search=None) -> list:
    """What a source calls before its commit: note_sightings, and the sources of the jobs it
    returned to the feed (one entry per job), for the "+N new" of the run. A failure is logged and
    costs the provenance of this run, never the jobs it found (the savepoints undo it)."""
    promoted: list = []
    try:
        note_sightings(db, seen, search, promoted=promoted)
    except Exception as e:
        logger.warning("Sightings of this run were not recorded: %s", type(e).__name__)
        return []
    return promoted


def note_sightings(db, seen: Iterable[Seen], search=None, search_id=None, promoted: Optional[list] = None) -> dict:
    """Record what a run saw. Returns {"sighted", "filled", "promoted"} and leaves the commit
    to the caller. Postings that are not stored in this account are skipped. "promoted" jobs are
    new to the feed; `promoted` collects the source of each."""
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
                    back: list = []
                    done = _note_chunk(db, {e: by_ext[e] for e in ext_ids}, sid, back)
                    db.flush()
                if promoted is not None:
                    promoted.extend(back)
                break
            except IntegrityError:
                # Another run wrote the same sighting in between (two scrapes may run at once);
                # the second pass finds its row.
                if attempt == 2:
                    raise
        for k, n in done.items():
            counts[k] += n
    return counts


def _note_chunk(db, by_ext: dict, sid, promoted: list) -> dict:
    from backend.models.db import Job, JobSighting
    from backend.scraper._shared.job_facts import apply_job_facts

    counts = {"sighted": 0, "filled": 0, "promoted": 0}
    now = datetime.now(timezone.utc)
    # Without the long texts: a company page reports every posting it lists on every run.
    jobs = (db.query(Job).options(load_only(
                Job.account_id, Job.external_id, Job.status, Job.ignored_reason, Job.search_id, Job.source,
                Job.pay_min, Job.pay_max, Job.pay_currency, Job.pay_period, Job.employment_type,
                Job.posted_at, Job.closes_at, Job.requisition_id, Job.loc_country, raiseload=False))
            .filter(Job.external_id.in_(list(by_ext))).all())
    known = {(row.job_id, row.origin_key): row for row in
             db.query(JobSighting).filter(JobSighting.job_id.in_([j.id for j in jobs])).all()} if jobs else {}
    for job in jobs:
        rows = by_ext[job.external_id]
        # One term may return a posting twice in a run: that is one sighting.
        by_key: dict = {}
        for s in rows:
            by_key.setdefault(origin_key(sid, s.source, s.query), []).append(s)
        for key, same in by_key.items():
            one, verdicts = same[-1], {s.kept for s in same}
            kept = True if True in verdicts else None if None in verdicts else False
            row = known.get((job.id, key))
            if row is None:
                db.add(JobSighting(job_id=job.id, account_id=job.account_id, search_id=sid,
                                   origin_key=key, source=one.source, query=one.query, url=one.url,
                                   source_job_id=one.source_job_id, kept=kept,
                                   first_seen_at=now, last_seen_at=now))
            else:
                row.last_seen_at = now
                row.times_seen = (row.times_seen or 0) + 1
                row.kept = kept
            counts["sighted"] += 1
        filled = [apply_job_facts(job, s.facts) for s in rows if s.facts]
        counts["filled"] += int(any(filled))
        # Neither a company page nor a job whose search was deleted names a search; those two are
        # told apart by the source.
        other = job.search_id != sid or (sid is None and job.source != rows[0].source)
        if (job.status == "ignored" and job.ignored_reason == FILTER and other
                and any(s.kept for s in rows)):
            kept = [s for s in rows if s.kept]
            if _promote(db, job, sid, kept):
                counts["promoted"] += 1
                promoted.append(kept[0].source)
    return counts
