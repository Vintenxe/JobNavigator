"""Job listing and management endpoints."""
import logging
from typing import Annotated, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, BackgroundTasks, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from sqlalchemy import desc, asc, func, or_
from backend.models.db import get_db, Job, find_company_by_name
from backend.api._input import job_link_field, str_field, uuid_filter
from backend.scraper._shared.dedup import make_external_id, make_content_hash, mark_ignored
from backend.analyzer.salary_extractor import apply_salary_to_job
from backend.analyzer.work_arrangement import apply_arrangement_to_job
from backend.analyzer.location import apply_location_to_job
from backend.job_monitor import launch_background, JobAlreadyRunningError
# LinkedIn extension enrichment — see sources/linkedin_extension.py
from backend.scraper._shared.link_kinds import job_link
from backend.scraper.sources.linkedin_extension import (
    enrich as _scrape_linkedin_ids,  # noqa: F401
    _linkedin_import_progress,
)
from backend.scraper._shared.filters import include_hit

logger = logging.getLogger("jobnavigator.jobs")

router = APIRouter(prefix="/jobs", tags=["jobs"])

def _score_resume_names(db, job) -> list[str]:
    """Résumé names an auto-score launch will cover; never fatal to the save itself."""
    try:
        from backend.analyzer.cv_scorer import resolve_score_resume_names
        return resolve_score_resume_names(db, job=job)
    except Exception as e:
        logger.warning(f"Could not resolve resume names for job {getattr(job, 'id', '?')}: {e}")
        return []


@router.post("/linkedin-import")
async def linkedin_import(request: Request, db: Session = Depends(get_db)):
    """Accept LinkedIn job IDs from the Chrome Extension, scrape via Voyager API in background."""
    # The extension can send a truncated or non-JSON body; a bare request.json()
    # makes that an unhandled JSONDecodeError (R4-T1-13).
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=422, detail="Body must be a JSON object")
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail="Body must be a JSON object")
    raw_ids = data.get("linkedin_ids", [])
    if raw_ids is None:
        raw_ids = []
    # A bare string is the dangerous shape: iterating it queues one junk id per
    # character (R4-T1-14). Anything that is not a list/tuple is a request error.
    if not isinstance(raw_ids, (list, tuple)):
        raise HTTPException(status_code=422,
                            detail="linkedin_ids must be a list of job ids")
    linkedin_ids = [str(lid).strip() for lid in raw_ids if lid]

    if not linkedin_ids:
        return {"accepted": 0, "message": "No IDs provided"}

    # Quick pre-check: how many are already in DB (for immediate feedback to extension)
    existing_li_ids = {
        r[0] for r in db.query(Job.linkedin_job_id).filter(Job.linkedin_job_id != None).all()
    }
    new_count = sum(1 for lid in linkedin_ids if lid not in existing_li_ids)

    async def _do():
        await _scrape_linkedin_ids(linkedin_ids)

    try:
        run_id = launch_background("linkedin_import", _do, trigger="manual")
    except JobAlreadyRunningError as e:
        logger.info("Duplicate linkedin_import trigger rejected (%s)", e)
        raise HTTPException(
            status_code=409,
            detail=f"{e.job_type} is already running",
        )
    # Progress is per account (R5-02) and reset only once this import is accepted: a 409
    # duplicate leaves the running import's counters alone. The task has not run yet.
    _linkedin_import_progress.clear()

    return {
        "accepted": len(linkedin_ids),
        "new": new_count,
        "already_imported": len(linkedin_ids) - new_count,
        "run_id": run_id,
        "message": f"Processing {new_count} new jobs ({len(linkedin_ids) - new_count} already imported)",
    }


@router.get("/linkedin-import/progress")
def linkedin_import_progress():
    """Poll the caller's own LinkedIn import progress (idle when it has none running)."""
    progress = dict(_linkedin_import_progress)
    if not progress:
        return {"status": "idle"}
    return progress


SALARY_STATES = ("posted", "estimated", "unknown")
SCORE_STATES = ("unscored", "scoring", "failed", "scored", "stale", "skipped")
EMPLOYMENT_TYPES = ("fulltime", "parttime", "contract", "temporary", "internship", "perdiem")
_COPIES = ("ignored", "duplicate")      # where a copy the feed hides sits (posting_links.py)


def _picked(raw, allowed, name) -> list:
    """The values of a comma list, each one of `allowed`; anything else is a 422."""
    vals = list(dict.fromkeys(v.strip().lower() for v in (raw or "").split(",") if v.strip()))
    bad = [v for v in vals if v not in allowed]
    if bad:
        raise HTTPException(status_code=422, detail=f"{name}: unknown {bad}; use {', '.join(allowed)}")
    return vals


def _posted_within(raw) -> tuple:
    """(days or None, include the unknown): "7", "7,unknown" or "unknown"."""
    vals = [v.strip().lower() for v in (raw or "").split(",") if v.strip()]
    days = [v for v in vals if v != "unknown"]
    if len(days) > 1 or any(not (d.isascii() and d.isdigit() and 0 < int(d) <= 3650) for d in days):
        raise HTTPException(status_code=422, detail="posted_within: a number of days, unknown, or both (7,unknown)")
    return (int(days[0]) if days else None), "unknown" in vals


def _matched_searches(raw) -> tuple:
    """(search ids, include the jobs no search found)."""
    vals = [v.strip() for v in (raw or "").split(",") if v.strip()]
    return [uuid_filter(v, "matched_search") for v in vals if v.lower() != "none"], any(v.lower() == "none" for v in vals)


def _more_filters(
    max_score: Optional[int] = None,
    # where the application goes (link_kinds.apply_target, stored on the job): a comma list of
    # systems (`greenhouse,lever`; `none` = not known), and whether it usually needs an account
    apply_ats: Optional[str] = None,
    needs_account: Optional[bool] = None,
    # posted = the posting or its source states pay; estimated = the H-1B filings' median; unknown
    salary_state: Optional[str] = None,
    # with min_salary / max_salary: keep the jobs whose yearly US pay is not known
    include_unknown_salary: bool = False,
    # comma list of EMPLOYMENT_TYPES and `unknown`
    employment_type: Optional[str] = None,
    # comma list of posting_facts.CLEARANCE_LEVELS, `any` (asks for one) and `unknown` (names none)
    clearance: Optional[str] = None,
    # days since the posting date; `7,unknown` keeps the jobs without one
    posted_within: Optional[str] = None,
    # comma list of SCORE_STATES; `scored` holds the stale ones too
    score_state: Optional[str] = None,
    # comma list of search ids that found the job (job_sightings); `none` = no search did
    matched_search: Optional[str] = None,
    # true = only jobs that may repeat another one in the feed; false = without them
    possible_copy: Optional[bool] = None,
) -> dict:
    """The filters every job list and filter menu shares beside the ones each names itself."""
    from backend.analyzer.posting_facts import CLEARANCE_LEVELS
    _picked(salary_state, SALARY_STATES, "salary_state")
    _picked(employment_type, EMPLOYMENT_TYPES + ("unknown",), "employment_type")
    _picked(clearance, CLEARANCE_LEVELS + ("any", "unknown"), "clearance")
    _picked(score_state, SCORE_STATES, "score_state")
    _posted_within(posted_within)
    _matched_searches(matched_search)
    return {"max_score": max_score, "apply_ats": apply_ats, "needs_account": needs_account,
            "salary_state": salary_state, "include_unknown_salary": include_unknown_salary,
            "employment_type": employment_type, "clearance": clearance, "posted_within": posted_within,
            "score_state": score_state, "matched_search": matched_search, "possible_copy": possible_copy}


@router.get("")
def list_jobs(
    status: Optional[str] = None,
    company: Optional[str] = None,
    min_score: Optional[int] = None,
    search_id: Optional[str] = None,
    h1b_verdict: Optional[str] = None,
    remote: Optional[bool] = None,
    location: Optional[str] = None,
    arrangement: Optional[str] = None,
    link_kind: Optional[str] = None,
    open_state: Optional[str] = None,
    source: Optional[str] = None,
    saved: Optional[bool] = None,
    title_search: Optional[str] = None,
    min_salary: Optional[int] = None,
    max_salary: Optional[int] = None,
    sort_by: Optional[str] = Query("date", pattern="^(date|score|salary|company)$"),
    # ge=0: without a lower bound a negative limit reaches Postgres as LIMIT -5,
    # which is a DataError the id handler then reports as a 500 (R4-T1-07).
    limit: Annotated[int, Query(ge=0, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    # brief=1 drops the long text fields (description, scoring report, H-1B snippet) for
    # pickers that only need title/company/scores; 200 full rows are several MB.
    brief: bool = False,
    # fields=id,title,... keeps only those keys of each row, for a client that reads many
    # rows and needs a few values (a full row is about 1.2 KB even with brief=1).
    fields: Optional[str] = None,
    more: dict = Depends(_more_filters),
    db: Session = Depends(get_db),
):
    q = db.query(Job)

    q = _apply_common_filters(
        q, status=status, company=_expand_company_filter(db, company), source=source,
        h1b_verdict=h1b_verdict, min_score=min_score, saved=saved, title_search=title_search,
        remote=remote, min_salary=min_salary, max_salary=max_salary, search_id=search_id,
        location=location, arrangement=arrangement, link_kind=link_kind, open_state=open_state,
        **more)

    total = q.count()

    if sort_by == "score":
        q = q.order_by(desc(Job.best_cv_score).nullslast(), Job.id)
    elif sort_by == "salary":
        q = q.order_by(desc(func.coalesce(Job.salary_max, Job.salary_min)).nullslast(), Job.id)
    elif sort_by == "company":
        q = q.order_by(asc(Job.company), Job.id)
    else:  # "date" (default)
        q = q.order_by(desc(Job.discovered_at), Job.id)   # id tiebreak: LIMIT/OFFSET over a tie-heavy sort is not stable without one

    jobs = q.offset(offset).limit(limit).all()

    # Batch-check which jobs have tailored resumes (most recent per job)
    from backend.models.db import Resume
    job_ids = [j.id for j in jobs]
    tailored_map = {}
    if job_ids:
        rows = db.query(Resume.job_id, Resume.id).filter(
            Resume.job_id.in_(job_ids), Resume.is_base == False
        ).order_by(Resume.updated_at.desc()).all()
        for jid, rid in rows:
            if jid not in tailored_map:
                tailored_map[jid] = rid

    # Batch per-job in-flight op lookup (O(N running jobs) once, O(1) per row)
    import backend.job_monitor as _mon
    in_flight_map: dict[str, list[str]] = {}
    in_flight_detail_map: dict[str, list[dict]] = {}
    for r in _mon.visible_running():
        if r.target_job_id is None:
            continue
        key = str(r.target_job_id)
        in_flight_map.setdefault(key, []).append(r.job_type)
        in_flight_detail_map.setdefault(key, []).append(
            {"job_type": r.job_type, "meta": r.meta})

    from backend.analyzer.score_keys import resume_names
    names = resume_names(db)
    also_on = _also_on(db, job_ids)
    skipped = _skipped_roles(db, jobs)
    origins = _copy_origins(db, jobs)
    facts = _feed_facts(db, jobs)
    rows = [
        _job_to_dict(
            j,
            tailored_resume_id=tailored_map.get(j.id),
            in_flight=in_flight_map.get(str(j.id), []),
            in_flight_detail=in_flight_detail_map.get(str(j.id), []),
            names=names,
            also_on=also_on.get(j.id, []),
            same_role_skipped=skipped.get(j.id),
            copy_of=origins.get(j.id),
            facts=facts[j.id],
        )
        for j in jobs
    ]
    if brief:
        for r in rows:
            for k in _BRIEF_DROPPED:
                r.pop(k, None)
            if r["clearance"]:
                r["clearance"] = {"level": r["clearance"]["level"]}
    keep = {f.strip() for f in (fields or "").split(",") if f.strip()}
    if keep:
        unknown = keep - set(rows[0]) if rows else set()
        if unknown:
            raise HTTPException(status_code=422, detail=f"fields: unknown {sorted(unknown)}")
        rows = [{k: v for k, v in r.items() if k in keep} for r in rows]
    return {"total": total, "jobs": rows}


# The long fields a `brief=1` listing leaves out; `matched_by_count` stays.
_BRIEF_DROPPED = ("description", "scoring_report", "score_meta", "h1b_jd_snippet", "benefits_evidence", "matched_by")


def _expand_company_filter(db, company):
    """Expand a comma-separated list of company names to include all aliases of each (e.g. 'Amazon' also matches 'Audible', 'AWS'); empty input returns None, and orphan names pass through unchanged."""
    if not company:
        return None
    vals = [c.strip() for c in company.split(",") if c.strip()]
    expanded = set()
    for v in vals:
        co = find_company_by_name(db, v)
        if co:
            expanded.add(co.name)
            for a in (co.aliases or []):
                expanded.add(a)
        else:
            expanded.add(v)
    return ",".join(sorted(expanded))


def _location_clause(raw):
    """OR of the picked places, each an AND of the parts the key names.

    A key is "CA", "CA:BC" or "CA:BC:vancouver", so picking a country keeps
    every job under it.

    A region is matched strictly. Letting a row with no region answer every
    region of its country would report 51 jobs in Alberta when 5 are known to
    be there. The one exception is a key that also names a city: the city
    already identifies the place, so "Vancouver, BC" still reaches the rows
    whose region the board never stated.
    """
    from backend.analyzer.location import split_key
    from sqlalchemy import and_, or_

    from backend.models.db import JobLocation

    clauses = []
    for key in [k.strip() for k in (raw or "").split(",") if k.strip()]:
        country, region, city = split_key(key)
        parts = [JobLocation.job_id == Job.id]
        if country:
            parts.append(JobLocation.country == country)
        if region:
            parts.append(or_(JobLocation.region == region, JobLocation.region.is_(None))
                         if city else JobLocation.region == region)
        if city:
            parts.append(JobLocation.city == city)
        if len(parts) > 1:
            clauses.append(and_(*parts))
    if not clauses:
        return None
    # EXISTS, not a join: a posting open in twenty-two cities must answer all
    # twenty-two filters without being returned twenty-two times.
    from sqlalchemy import exists
    return or_(*[exists().where(clause) for clause in clauses])


ARRANGEMENTS = ("remote", "hybrid", "onsite", "unknown")


def _arrangement_clause(raw):
    """OR of the picked work arrangements.

    A posting carries a set, so one offered both remote and hybrid answers
    either filter. "unknown" is its own value - all three flags NULL - and is
    never folded into "not remote".
    """
    from sqlalchemy import and_, or_

    picked = [v.strip().lower() for v in (raw or "").split(",") if v.strip()]
    columns = {"remote": Job.arr_remote, "hybrid": Job.arr_hybrid,
               "onsite": Job.arr_onsite}
    clauses = []
    for value in picked:
        if value in columns:
            clauses.append(columns[value].is_(True))
        elif value == "unknown":
            clauses.append(and_(Job.arr_remote.is_(None), Job.arr_hybrid.is_(None),
                                Job.arr_onsite.is_(None)))
    return or_(*clauses) if clauses else None


def _open_state_clause(open_state):
    """Posting filter (still_open.py): closed = checked closed; open = everything else."""
    vals = {v.strip() for v in (open_state or "").split(",") if v.strip()}
    if vals == {"closed"}:
        return Job.open_state == "closed"
    if vals == {"open"}:
        return Job.open_state.is_(None) | (Job.open_state != "closed")
    return None


def _link_kind_clause(link_kind):
    """`direct`, `board`, `easy_apply` (comma list) as a filter, or None (scraper/_shared/link_kinds.py)."""
    vals = [v.strip() for v in (link_kind or "").split(",") if v.strip()]
    return Job.link_kind.in_(vals) if vals else None


def _seen_by():
    """(job_id, search_id) for every search that found a job, itself or through a copy the feed
    hides under it: the subquery behind `matched_search`, `search_id` and the Search menu."""
    from sqlalchemy import select, union_all
    from sqlalchemy.orm import aliased
    from backend.models.db import JobSighting
    copy = aliased(Job)
    own = select(JobSighting.job_id.label("job_id"), JobSighting.search_id.label("search_id")).where(
        JobSighting.search_id.isnot(None))
    hidden = (select(copy.duplicate_of, JobSighting.search_id).join(copy, copy.id == JobSighting.job_id)
              .where(JobSighting.search_id.isnot(None), copy.duplicate_of.isnot(None), copy.status.in_(_COPIES)))
    return union_all(own, hidden).subquery()


def _found_by(search_ids):
    """Jobs one of these searches found; every search when None."""
    from sqlalchemy import select
    seen = _seen_by()
    ids = select(seen.c.job_id)
    return Job.id.in_(ids if search_ids is None else ids.where(seen.c.search_id.in_(search_ids)))


def _salary_state_case():
    """posted | estimated | unknown as SQL; `_salary_state` is the same rule for one job."""
    from sqlalchemy import and_, case
    from backend.scraper._shared.job_facts import POSTED_SALARY_SOURCES
    has_yearly = or_(Job.salary_min.isnot(None), Job.salary_max.isnot(None))
    return case(
        (or_(Job.pay_min.isnot(None), Job.pay_max.isnot(None),
             and_(has_yearly, Job.salary_source.in_(POSTED_SALARY_SOURCES))), "posted"),
        (and_(has_yearly, Job.salary_source == "lca_estimate"), "estimated"),
        else_="unknown")


def _salary_state(j) -> str:
    from backend.scraper._shared.job_facts import POSTED_SALARY_SOURCES
    yearly = j.salary_min is not None or j.salary_max is not None
    if j.pay_min is not None or j.pay_max is not None or (yearly and j.salary_source in POSTED_SALARY_SOURCES):
        return "posted"
    return "estimated" if yearly and j.salary_source == "lca_estimate" else "unknown"


# Runs that score the job they name; a sweep names none and holds its jobs in claimed_jobs().
_SCORING_RUNS = ("analyze_job", "score_resume")


def _being_scored() -> tuple:
    """(job ids a run is scoring now, job ids a sweep has picked and may still be working on)."""
    import backend.job_monitor as _mon
    from backend.analyzer.cv_scorer import claimed_jobs
    running = {r.target_job_id for r in _mon.visible_running()
               if r.target_job_id is not None and r.job_type in _SCORING_RUNS}
    return running, claimed_jobs()


def _score_state_case():
    """The score state as SQL, all but `stale`, which only a comparison of the texts can tell."""
    from sqlalchemy import Text, case, cast
    running, claimed = _being_scored()
    whens = []
    if running:
        whens.append((Job.id.in_(running), "scoring"))
    whens += [(Job.score_error.isnot(None), "failed"),
              (Job.best_cv_score.isnot(None), "scored"),
              (cast(Job.cv_scores, Text).like('%"\\_skipped"%', escape="\\"), "skipped")]
    if claimed:
        whens.append((Job.id.in_(claimed), "scoring"))
    return case(*whens, else_="unscored")


def _stale_reasons(db, jobs) -> dict:
    """{job id: {score key: [reasons]}} for the scores whose résumé, posting or rubric changed
    since; empty when that cannot be told."""
    jobs = [j for j in jobs if j.score_meta]
    if not jobs:
        return {}
    from backend.analyzer.score_meta import stale_reasons_for
    return stale_reasons_for(db, jobs) or {}


def _is_stale(j, reasons) -> bool:
    """Whether the score the feed shows (the best résumé's) is out of date."""
    if not reasons:
        return False
    return bool(reasons.get(j.best_cv)) if j.best_cv in (j.score_meta or {}) else any(reasons.values())


def _stale_clause(q):
    """SQL: the jobs of `q` whose score is stale. Reads what the comparison needs and no more: whole
    rows, with their texts, took seconds on a large feed."""
    # By a subquery: `q` may be a SELECT DISTINCT, which PostgreSQL refuses over a JSON column.
    has_meta = Job.score_meta.isnot(None) & Job.best_cv_score.isnot(None)
    scored = q.with_entities(Job.id).filter(has_meta)
    rows = (q.session.query(Job.id, Job.best_cv, Job.score_meta, Job.posting_hash)
            .filter(Job.id.in_(scored)).all())
    reasons = _stale_reasons(q.session, rows)
    stale, fresh = [], []
    for r in rows:
        (stale if _is_stale(r, reasons.get(r.id)) else fresh).append(r.id)
    # Name the shorter list: after a change of the rubric every score of a large feed is stale, and
    # the facets put this clause into a query per menu.
    return Job.id.in_(stale) if len(stale) <= len(fresh) else has_meta & Job.id.notin_(fresh)


def _score_state_clause(q, raw, stale=None):
    """The jobs of `q` in one of the states. `stale` is worked out over q's own filters, so this
    filter goes last; `stale` (a _stale_clause) when the caller has it already."""
    picked = _picked(raw, SCORE_STATES, "score_state")
    plain = [v for v in picked if v != "stale"]
    clauses = [_score_state_case().in_(plain)] if plain else []
    if "stale" in picked and "scored" not in picked:
        clauses.append((_stale_clause(q) if stale is None else stale) & (_score_state_case() == "scored"))
    return or_(*clauses)


def _employment_clause(value):
    if value == "unknown":
        return Job.employment_type.is_(None)
    return ("," + Job.employment_type + ",").like(f"%,{value},%")


def _clearance_clause(value):
    if value == "unknown":
        return Job.clearance.is_(None)
    if value == "any":
        return Job.clearance.isnot(None) & (Job.clearance != "none_required")
    return Job.clearance == value


def _posted_clause(raw):
    from datetime import datetime, timedelta, timezone
    days, unknown = _posted_within(raw)
    clauses = [Job.posted_at.is_(None)] if unknown else []
    if days is not None:
        clauses.append(Job.posted_at >= datetime.now(timezone.utc) - timedelta(days=days))
    return or_(*clauses)


def _possible_copy_clause():
    """A job left in the feed that has the text of another one there (posting_links.py): the same
    role again, or another opening of it. `_is_possible_copy` is the same rule for one job."""
    from sqlalchemy import and_
    return and_(Job.duplicate_of.isnot(None), func.coalesce(Job.status, "new").notin_(_COPIES),
                func.coalesce(Job.copy_kind, "") != "link")


def _is_possible_copy(j) -> bool:
    return bool(j.duplicate_of) and (j.status or "new") not in _COPIES and j.copy_kind != "link"


def _apply_common_filters(q, status=None, company=None, source=None, h1b_verdict=None,
                          min_score=None, saved=None, title_search=None, remote=None,
                          min_salary=None, max_salary=None, search_id=None,
                          location=None, arrangement=None, link_kind=None, open_state=None,
                          max_score=None, apply_ats=None, needs_account=None, salary_state=None,
                          include_unknown_salary=False, employment_type=None, clearance=None,
                          posted_within=None, score_state=None, matched_search=None, possible_copy=None,
                          stale=None):
    """Apply shared filter logic for job list and filter-list endpoints."""
    clause = _link_kind_clause(link_kind)
    if clause is not None:
        q = q.filter(clause)
    clause = _open_state_clause(open_state)
    if clause is not None:
        q = q.filter(clause)
    if status:
        vals = [s.strip() for s in status.split(",") if s.strip()]
        q = q.filter(Job.status.in_(vals)) if len(vals) > 1 else q.filter(Job.status == vals[0])
    if company:
        vals = [c.strip() for c in company.split(",") if c.strip()]
        # Caller is expected to pre-expand aliases via _expand_company_filter
        q = q.filter(func.lower(Job.company).in_([v.lower() for v in vals]))
    if source:
        vals = [s.strip() for s in source.split(",") if s.strip()]
        q = q.filter(Job.source.in_(vals)) if len(vals) > 1 else q.filter(Job.source == vals[0])
    if h1b_verdict:
        vals = [v.strip() for v in h1b_verdict.split(",") if v.strip()]
        q = q.filter(Job.h1b_verdict.in_(vals)) if len(vals) > 1 else q.filter(Job.h1b_verdict == vals[0])
    if min_score is not None:
        q = q.filter(Job.best_cv_score >= float(min_score))
    if saved is not None:
        q = q.filter(Job.saved == saved)
    if title_search:
        q = q.filter(Job.title.ilike(f"%{title_search}%"))
    if remote is not None:
        q = q.filter(Job.remote == remote)
    # A posting may state one end only ("from $120,000"): that end is then both. A job without a
    # yearly US figure (none, hourly, another currency) is left out unless it is asked to stay.
    low, high = func.coalesce(Job.salary_min, Job.salary_max), func.coalesce(Job.salary_max, Job.salary_min)
    fits = [c for c in (high >= min_salary if min_salary is not None else None,
                        low <= max_salary if max_salary is not None else None) if c is not None]
    for clause in fits:
        q = q.filter(or_(clause, low.is_(None)) if include_unknown_salary else clause)
    if search_id:
        sid = uuid_filter(search_id, "search_id")
        q = q.filter(or_(Job.search_id == sid, _found_by([sid])))
    clause = _location_clause(location)
    if clause is not None:
        q = q.filter(clause)
    clause = _arrangement_clause(arrangement)
    if clause is not None:
        q = q.filter(clause)
    if max_score is not None:
        q = q.filter(Job.best_cv_score <= float(max_score))
    if apply_ats:
        vals = {v.strip() for v in apply_ats.split(",") if v.strip()}
        named = Job.apply_ats.in_(vals - {"none"})
        q = q.filter(or_(named, Job.apply_ats.is_(None)) if "none" in vals else named)
    if needs_account is not None:
        q = q.filter(Job.needs_account.is_(needs_account))
    if salary_state:
        q = q.filter(_salary_state_case().in_(_picked(salary_state, SALARY_STATES, "salary_state")))
    if employment_type:
        q = q.filter(or_(*(_employment_clause(v.strip().lower()) for v in employment_type.split(",") if v.strip())))
    if clearance:
        q = q.filter(or_(*(_clearance_clause(v.strip().lower()) for v in clearance.split(",") if v.strip())))
    if posted_within:
        q = q.filter(_posted_clause(posted_within))
    if matched_search:
        ids, none = _matched_searches(matched_search)
        clauses = ([_found_by(ids)] if ids else []) + ([~_found_by(None)] if none else [])
        q = q.filter(or_(*clauses))
    if possible_copy is not None:
        q = q.filter(_possible_copy_clause() if possible_copy else ~_possible_copy_clause())
    if score_state:
        q = q.filter(_score_state_clause(q, score_state, stale))
    return q


def _unscored_filter():
    """New/saved jobs with no scores yet. ORM (not text()) so the account scoping applies
    (MT-4); cv_scorer's predicate is the old `cv_scores::text = '{}'` as a portable CAST."""
    from backend.analyzer.cv_scorer import unscored_filter
    return (Job.status.in_(("new", "saved")), unscored_filter())


@router.get("/feed-stats")
def feed_stats(db: Session = Depends(get_db)):
    """Global counts for the v2 feed header — arrived today + not-yet-scored — since the paged /jobs response only sees the current page."""
    from datetime import datetime, timezone
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    arrived_today = db.query(func.count(Job.id)).filter(Job.discovered_at >= start).scalar() or 0
    unscored = db.query(func.count(Job.id)).filter(*_unscored_filter()).scalar() or 0
    return {"arrived_today": int(arrived_today), "unscored": int(unscored)}


@router.get("/unscored-ids")
def unscored_ids(limit: Annotated[int, Query(ge=0, le=10000)] = 500, db: Session = Depends(get_db)):
    """IDs of not-yet-scored new/saved jobs; the header's "Score N unscored" action scores exactly these, since they sort to the bottom by score and won't be on the feed page."""
    rows = (db.query(Job.id).filter(*_unscored_filter())
            .order_by(Job.discovered_at.desc()).limit(limit).all())
    return {"ids": [str(r[0]) for r in rows]}


@router.get("/companies/list")
def list_job_companies(
    status: Optional[str] = None,
    source: Optional[str] = None,
    h1b_verdict: Optional[str] = None,
    min_score: Optional[int] = None,
    saved: Optional[bool] = None,
    title_search: Optional[str] = None,
    remote: Optional[bool] = None,
    location: Optional[str] = None,
    arrangement: Optional[str] = None,
    link_kind: Optional[str] = None,
    open_state: Optional[str] = None,
    min_salary: Optional[int] = None,
    max_salary: Optional[int] = None,
    search_id: Optional[str] = None,
    counts: Optional[bool] = None,
    more: dict = Depends(_more_filters),
    db: Session = Depends(get_db),
):
    """Return distinct canonical company names from jobs matching current filters, sorted, with aliases collapsed to their parent (e.g. 'Audible' -> 'Amazon'); with ?counts=1, returns [{name, count}] sorted by open-role count."""
    from backend.models.db import build_company_lookup
    if counts:
        from sqlalchemy import func
        cq = db.query(Job.company, func.count(Job.id)).filter(Job.company.isnot(None), Job.company != "")
        cq = _apply_common_filters(cq, status=status, source=source, h1b_verdict=h1b_verdict,
                                   min_score=min_score, saved=saved, title_search=title_search,
                                   remote=remote, location=location, arrangement=arrangement, link_kind=link_kind, open_state=open_state, min_salary=min_salary, max_salary=max_salary,
                                   search_id=search_id, **more).group_by(Job.company)
        lookup = build_company_lookup(db)
        agg = {}
        for name, cnt in cq.all():
            co = lookup.get((name or "").lower())
            cname = co.name if co else name
            agg[cname] = agg.get(cname, 0) + cnt
        return [{"name": n, "count": c} for n, c in sorted(agg.items(), key=lambda x: (-x[1], x[0].lower()))]
    q = db.query(Job.company).distinct().filter(Job.company.isnot(None), Job.company != "")
    q = _apply_common_filters(q, status=status, source=source, h1b_verdict=h1b_verdict,
                              min_score=min_score, saved=saved, title_search=title_search,
                              remote=remote, location=location, arrangement=arrangement, link_kind=link_kind, open_state=open_state, min_salary=min_salary, max_salary=max_salary,
                              search_id=search_id, **more)
    raw_names = [r[0] for r in q.all()]
    lookup = build_company_lookup(db)
    canonical = set()
    for raw in raw_names:
        co = lookup.get((raw or "").lower())
        canonical.add(co.name if co else raw)
    return sorted(canonical, key=str.lower)


@router.get("/sources/list")
def list_job_sources(
    counts: Optional[bool] = None,
    status: Optional[str] = None,
    company: Optional[str] = None,
    h1b_verdict: Optional[str] = None,
    min_score: Optional[int] = None,
    saved: Optional[bool] = None,
    title_search: Optional[str] = None,
    remote: Optional[bool] = None,
    location: Optional[str] = None,
    arrangement: Optional[str] = None,
    link_kind: Optional[str] = None,
    open_state: Optional[str] = None,
    min_salary: Optional[int] = None,
    max_salary: Optional[int] = None,
    search_id: Optional[str] = None,
    more: dict = Depends(_more_filters),
    db: Session = Depends(get_db),
):
    """Return distinct source values from jobs matching current filters, sorted."""
    company = _expand_company_filter(db, company)
    # ?counts=1 returns [{name, count}] so the dropdown can show how many jobs each value has
    q = (db.query(Job.source, func.count(Job.id)) if counts else db.query(Job.source).distinct()).filter(Job.source.isnot(None), Job.source != "")
    q = _apply_common_filters(q, status=status, company=company, h1b_verdict=h1b_verdict,
                              min_score=min_score, saved=saved, title_search=title_search,
                              remote=remote, location=location, arrangement=arrangement, link_kind=link_kind, open_state=open_state, min_salary=min_salary, max_salary=max_salary,
                              search_id=search_id, **more)
    if counts:
        return [{"name": r[0], "count": r[1]} for r in q.group_by(Job.source).order_by(Job.source).all()]
    rows = q.order_by(Job.source).all()
    return [r[0] for r in rows]


@router.get("/verdicts/list")
def list_job_verdicts(
    counts: Optional[bool] = None,
    status: Optional[str] = None,
    company: Optional[str] = None,
    source: Optional[str] = None,
    min_score: Optional[int] = None,
    saved: Optional[bool] = None,
    title_search: Optional[str] = None,
    remote: Optional[bool] = None,
    location: Optional[str] = None,
    arrangement: Optional[str] = None,
    link_kind: Optional[str] = None,
    open_state: Optional[str] = None,
    min_salary: Optional[int] = None,
    max_salary: Optional[int] = None,
    search_id: Optional[str] = None,
    more: dict = Depends(_more_filters),
    db: Session = Depends(get_db),
):
    """Return distinct h1b_verdict values from jobs matching current filters."""
    company = _expand_company_filter(db, company)
    # ?counts=1 returns [{name, count}] so the dropdown can show how many jobs each value has
    q = (db.query(Job.h1b_verdict, func.count(Job.id)) if counts else db.query(Job.h1b_verdict).distinct()).filter(Job.h1b_verdict.isnot(None), Job.h1b_verdict != "")
    q = _apply_common_filters(q, status=status, company=company, source=source,
                              min_score=min_score, saved=saved, title_search=title_search,
                              remote=remote, location=location, arrangement=arrangement, link_kind=link_kind, open_state=open_state, min_salary=min_salary, max_salary=max_salary,
                              search_id=search_id, **more)
    if counts:
        return [{"name": r[0], "count": r[1]} for r in q.group_by(Job.h1b_verdict).order_by(Job.h1b_verdict).all()]
    rows = q.order_by(Job.h1b_verdict).all()
    return [r[0] for r in rows]


# The Score menu's preset thresholds; `score_bands` answers "how many would each
# of these leave?" over everything the other filters already narrowed to.
_SCORE_BANDS = (70, 80, 90)
# The posting ages the feed's Posted menu offers, in days.
_POSTED_BANDS = ("1", "3", "7", "14", "30", "unknown")
# The fixed order the feed's H-1B menu lists verdicts in.
_VERDICT_ORDER = {"likely": 0, "possible": 1, "unlikely": 2, "unknown": 3}


@router.get("/facets")
def job_facets(
    status: Optional[str] = None,
    company: Optional[str] = None,
    source: Optional[str] = None,
    h1b_verdict: Optional[str] = None,
    min_score: Optional[int] = None,
    saved: Optional[bool] = None,
    title_search: Optional[str] = None,
    remote: Optional[bool] = None,
    location: Optional[str] = None,
    arrangement: Optional[str] = None,
    link_kind: Optional[str] = None,
    open_state: Optional[str] = None,
    min_salary: Optional[int] = None,
    max_salary: Optional[int] = None,
    search_id: Optional[str] = None,
    more: dict = Depends(_more_filters),
    db: Session = Depends(get_db),
):
    """Every filter menu's options and counts in one answer, so the feed's menus
    narrow each other instead of each showing global totals.

    Takes the same query params as GET /jobs and runs them through the same filter
    builder (`_apply_common_filters`). Each dimension is counted over the jobs
    matching all the OTHER active filters but NOT its own — with Company = Acme
    selected, `companies` still lists every other company that survives the rest of
    the filters, so you can switch selection without clearing first.

    Counts are over the whole result set, not the loaded page. A value that is
    currently selected but no longer matches is still listed, with count 0, so the
    menu can show it as picked instead of dropping it silently.

    Returns {companies, sources, h1b_verdicts, statuses, locations, score_bands,
    salary_states, employment_types, clearances, posted_bands, score_states, searches,
    possible_copies, …}, each a list of {name, count}; `score_bands` names the threshold ("70") and
    counts the jobs at or above it with the score filter itself lifted.
    `locations` carries a `key` for the filter and a `level` (0 country, 1 region,
    2 city) for the menu's indentation, and a country's count includes every job
    under it.
    """
    from backend.analyzer.posting_facts import CLEARANCE_LEVELS
    expanded = _expand_company_filter(db, company)
    base = dict(status=status, company=expanded, source=source, h1b_verdict=h1b_verdict,
                min_score=min_score, saved=saved, title_search=title_search, remote=remote, location=location, arrangement=arrangement, link_kind=link_kind, open_state=open_state,
                min_salary=min_salary, max_salary=max_salary, search_id=search_id, **more)
    if "stale" in (more["score_state"] or ""):
        # one reading for all the menus below
        base["stale"] = _stale_clause(db.query(Job))

    def _counts(col, drop):
        """(value, count) rows for one column with that column's own filter lifted."""
        kw = dict(base)
        kw[drop] = None
        q = db.query(col, func.count(Job.id)).filter(col.isnot(None), col != "")
        return _apply_common_filters(q, **kw).group_by(col).all()

    def _open_state_counts():
        """open / closed counts with the Posting filter itself lifted."""
        kw = dict(base)
        kw["open_state"] = None
        q = _apply_common_filters(db.query(func.count(Job.id)), **kw)
        closed = int(q.filter(Job.open_state == "closed").scalar() or 0)
        total = int(_apply_common_filters(db.query(func.count(Job.id)), **kw).scalar() or 0)
        return [{"name": "open", "count": total - closed}, {"name": "closed", "count": closed}]

    def _lifted(entity, drop):
        """A query over the jobs the other filters leave, with `drop`'s own filter lifted."""
        kw = dict(base)
        kw[drop] = None
        return _apply_common_filters(db.query(*entity), **kw)

    def _case_counts(case_, drop, names):
        found = dict(_lifted((case_, func.count(Job.id)), drop).group_by(case_).all())
        return [{"name": n, "count": int(found.get(n, 0))} for n in names]

    def _sums(drop, clauses: dict):
        """One count per clause in one query: {name: jobs it would leave}."""
        from sqlalchemy import case
        row = _lifted([func.sum(case((c, 1), else_=0)) for c in clauses.values()], drop).one()
        return [{"name": n, "count": int(v or 0)} for n, v in zip(clauses, row)]

    def _search_counts():
        """The searches that found the jobs, by id and name; "none" for the jobs no search did."""
        from backend.models.db import Search
        seen = _seen_by()
        rows = (_lifted((seen.c.search_id, func.count(func.distinct(Job.id))), "matched_search")
                .join(seen, seen.c.job_id == Job.id).group_by(seen.c.search_id).all())
        names = dict(db.query(Search.id, Search.name).all())
        count = {sid: int(n) for sid, n in rows if sid in names}
        picked, _none = _matched_searches(more.get("matched_search"))
        count.update({sid: 0 for sid in picked if sid in names and sid not in count})
        out = [{"id": str(sid), "name": names[sid], "count": n}
               for sid, n in sorted(count.items(), key=lambda kv: (-kv[1], (names[kv[0]] or "").lower()))]
        nobody = _lifted((func.count(Job.id),), "matched_search").filter(~_found_by(None)).scalar()
        return out + [{"id": "none", "name": "none", "count": int(nobody or 0)}]

    def _pad(rows, selected):
        """Keep a selected-but-now-empty value in the menu, at 0."""
        have = {name for name, _ in rows}
        return rows + [(v, 0) for v in selected if v not in have]

    def _selected(raw):
        return [v.strip() for v in (raw or "").split(",") if v.strip()]

    # companies — aliases collapse onto their parent, as in /jobs/companies/list
    from backend.models.db import build_company_lookup
    lookup = build_company_lookup(db)
    agg: dict[str, int] = {}
    for name, cnt in _counts(Job.company, "company"):
        co = lookup.get((name or "").lower())
        cname = co.name if co else name
        agg[cname] = agg.get(cname, 0) + cnt
    # the selection is checked against the names the UI shows (canonical), not the
    # alias-expanded list the query ran with
    for picked in _selected(company):
        co = lookup.get(picked.lower())
        cname = co.name if co else picked
        agg.setdefault(cname, 0)
    companies = [{"name": n, "count": c}
                 for n, c in sorted(agg.items(), key=lambda x: (-x[1], x[0].lower()))]

    sources = [{"name": n, "count": c}
               for n, c in sorted(_pad(_counts(Job.source, "source"), _selected(source)),
                                  key=lambda x: x[0])]
    verdicts = [{"name": n, "count": c}
                for n, c in sorted(_pad(_counts(Job.h1b_verdict, "h1b_verdict"), _selected(h1b_verdict)),
                                   key=lambda x: (_VERDICT_ORDER.get(x[0], 99), x[0]))]
    statuses = [{"name": n, "count": c}
                for n, c in sorted(_pad(_counts(Job.status, "status"), _selected(status)),
                                   key=lambda x: x[0])]

    # locations — one row per resolved place, rolled up so a country carries the
    # sum of its regions and cities. The list is ordered coarse to fine, which is
    # how the menu indents it.
    from backend.analyzer.location import label_for, key_for
    loc_kw = dict(base)
    loc_kw["location"] = None
    from backend.models.db import JobLocation
    loc_rows = _apply_common_filters(
        db.query(JobLocation.country, JobLocation.region, JobLocation.city,
                 func.count(func.distinct(Job.id))),
        **loc_kw
    ).join(JobLocation, JobLocation.job_id == Job.id).filter(
        JobLocation.country.isnot(None)).group_by(
        JobLocation.country, JobLocation.region, JobLocation.city).all()

    from backend.analyzer.location import split_key

    # The candidate places, then a count per place under exactly the predicate
    # `_location_clause` uses. Counting by a plain group-by instead would make
    # the menu disagree with the click: a row stored as "Canada" with no region
    # answers a "BC, Canada" filter, and must therefore be counted under it.
    candidates = set()
    for country, region, city, _cnt in loc_rows:
        candidates.add((country, None, None))
        if region:
            candidates.add((country, region, None))
        if city:
            candidates.add((country, region, city))
    # A city seen both with and without a region yields two keys for one set of
    # jobs. The region-bearing key already reaches the region-less rows, so the
    # bare one is dropped.
    with_region = {(c, city) for c, r, city in candidates if r and city}
    candidates = {(c, r, city) for c, r, city in candidates
                  if r or not city or (c, city) not in with_region}
    candidates.update(split_key(k) for k in _selected(location))

    def _covers(key, row):
        kc, kr, kcity = key
        rc, rr, rcity = row
        if kc and rc != kc:
            return False
        if kr and rr != kr and not (kcity and rr is None):
            return False
        if kcity and rcity != kcity:
            return False
        return True

    roll = {key: sum(cnt for country, region, city, cnt in loc_rows
                     if _covers(key, (country, region, city)))
            for key in candidates}

    def _depth(entry):
        country, region, city = entry
        if city:
            return 2 if region else 1
        return 1 if region else 0

    # A city that is also its region's name ("Sao Paulo, Sao Paulo, Brazil") is
    # one place, not two levels: keep the region entry, drop the city one when
    # it counts the same jobs.
    def _same_place(entry):
        country, region, city = entry
        return bool(region and city and region.strip().lower() == city.strip().lower()
                    and roll.get((country, region, None)) == roll.get(entry))
    roll = {k: v for k, v in roll.items() if not _same_place(k)}

    # Busiest first at every level, tree order kept: a country row, then its
    # regions by count, each followed by its cities by count; region-less
    # cities sort with the regions.
    def _order(kv):
        (country, region, city), count = kv
        cc = roll.get((country, None, None), 0)
        if not region and not city:
            return (-cc, country or "", 0, 0, "", 0, 0, "")
        rc = roll.get((country, region, None), count) if region else count
        if region and not city:
            return (-cc, country or "", 1, -rc, region, 0, 0, "")
        return (-cc, country or "", 1, -rc, region or "", 1, -count, city or "")

    locations = [
        {"key": key_for(*entry), "name": label_for(*entry),
         "count": count, "level": _depth(entry)}
        for entry, count in sorted(roll.items(), key=_order)
    ]

    # arrangements — counted with the arrangement filter itself lifted. A posting
    # offered two ways is counted under both, so these do not sum to the total.
    arr_kw = dict(base)
    arr_kw["arrangement"] = None
    arrangements = []
    for value in ARRANGEMENTS:
        clause = _arrangement_clause(value)
        q = _apply_common_filters(db.query(func.count(func.distinct(Job.id))), **arr_kw)
        arrangements.append({"name": value,
                             "count": int(q.filter(clause).scalar() or 0)})

    # score bands: the score filter is the one lifted, so each preset says how many
    # jobs it would leave from where the other filters already stand
    score_kw = dict(base)
    score_kw["min_score"] = None
    score_bands = []
    for n in _SCORE_BANDS:
        q = _apply_common_filters(db.query(func.count(Job.id)), **score_kw)
        score_bands.append({"name": str(n),
                            "count": int(q.filter(Job.best_cv_score >= float(n)).scalar() or 0)})

    return {
        "companies": companies,
        "sources": sources,
        "h1b_verdicts": verdicts,
        "statuses": statuses,
        "locations": locations,
        "arrangements": arrangements,
        "score_bands": score_bands,
        "salary_states": _case_counts(_salary_state_case(), "salary_state", SALARY_STATES),
        "employment_types": _sums("employment_type", {v: _employment_clause(v) for v in EMPLOYMENT_TYPES + ("unknown",)}),
        # `any` is the sum of the levels but none_required
        "clearances": _sums("clearance", {v: _clearance_clause(v) for v in CLEARANCE_LEVELS + ("any", "unknown")}),
        "posted_bands": _sums("posted_within", {v: _posted_clause(v) for v in _POSTED_BANDS}),
        # Without `stale`: telling it apart reads every scored job, too much for a menu.
        "score_states": _case_counts(_score_state_case(), "score_state", [v for v in SCORE_STATES if v != "stale"]),
        "searches": _search_counts(),
        "possible_copies": _sums("possible_copy", {"true": _possible_copy_clause()}),
        "open_states": _open_state_counts(),
        "link_kinds": [{"name": n, "count": c}
                       for n, c in _pad(_counts(Job.link_kind, "link_kind"), _selected(link_kind))],
    }


def _another_posting(url: str | None, row) -> bool:
    """True when the link proves it is not the posting `row` is: another requisition number, or
    another id in a job system `row` has an id in. A company posts one title under many
    requisitions, so company + title alone says nothing then. A link that proves nothing (another
    site, an unknown system) is False."""
    from types import SimpleNamespace
    from backend.scraper._shared.posting_links import distinct_requisitions, keys_of
    from backend.scraper._shared.postings import posting_key, requisition_of_key
    key = posting_key(url) if url else None
    if not key:
        return False
    known = {k for k in [row.posting_key] + keys_of(row) if k}
    if key in known:
        return False
    if requisition_of_key(key) and (row.requisition_id or any(map(requisition_of_key, known))):
        return distinct_requisitions(SimpleNamespace(url=url, apply_url=None, posting_key=key), row)
    return key.split(":")[0] in {k.split(":")[0] for k in known}


def _posting_kept(db, row):
    """The job a stored row stands for: the one it repeats, or itself when it is no copy or is an
    opening of its own, in the feed under another requisition number."""
    from backend.scraper._shared.posting_links import distinct_requisitions
    original = db.query(Job).filter(Job.id == row.duplicate_of).first() if row.duplicate_of else None
    if original is None or ((row.status or "new") not in _COPIES and distinct_requisitions(row, original)):
        return row
    return original


def _known_posting(db, external_id: str, content_hash: str, url: str | None = None):
    """The stored row a saved posting already is: the same URL (external_id), the same posting
    under another spelling of its link (posting_key, scraper/_shared/postings.py), or the same
    company + title reached by another URL (content_hash) unless the link names another posting
    (`_another_posting`). A duplicate answers with the posting it repeats (`_posting_kept`).

    An `ignored` row matches on its URL only (R30 S-10). It is a scraper's dedup memory of a
    job one search's filters dropped, and it must not refuse the user's own save of the same
    role from another site. New ignored rows carry no content_hash (`mark_ignored`); the
    status test covers the ones stored with a hash before that."""
    from backend.scraper._shared.postings import posting_key
    not_ignored = (Job.status.is_(None)) | (Job.status != "ignored")
    row = db.query(Job).filter(Job.external_id == external_id).first()
    key = posting_key(url) if url else None
    if row is None and key:
        row = (db.query(Job).filter(Job.posting_key == key, not_ignored)
               .order_by(Job.discovered_at.asc()).first())
    if row is None:
        same_title = (db.query(Job).filter(Job.content_hash == content_hash, not_ignored)
                      .order_by(Job.discovered_at.asc()).all())
        row = next((j for j in same_title if not _another_posting(url, j)), None)
    return _posting_kept(db, row) if row is not None else None


def _extension_rejection(db, ext_search, title: str, company: str) -> tuple:
    """(log line, message for the user) when the Extension search's own title and company filters
    drop this posting, else (None, None)."""
    import re as _re
    from backend.models.db import get_global_title_exclude
    if ext_search is None:
        return None, None
    title_lower = title.lower()
    include_kw = ext_search.title_include_keywords or []
    exclude_kw = list(set((ext_search.title_exclude_keywords or []) + get_global_title_exclude(db)))
    if include_kw and not any(include_hit(kw, title_lower) for kw in include_kw):
        return (f"title-include miss: needed any of {include_kw}",
                "title matches none of the required keywords (" + ", ".join(include_kw) + ")")
    matched = [kw for kw in exclude_kw if _re.search(r'\b' + _re.escape(kw) + r'\b', title, _re.IGNORECASE)]
    if matched:
        return (f"title-exclude hit: {', '.join(matched)}",
                "title excluded by " + ", ".join(f"'{kw}'" for kw in matched))
    for excl in (ext_search.company_exclude or []):
        if excl and excl.lower() == company.lower():
            return f"company-exclude: {excl}", f"company excluded by '{excl}'"
    return None, None


@router.post("/save-from-extension")
async def save_from_extension(body: dict, db: Session = Depends(get_db)):
    """Save a job from the Chrome Extension to the Job Feed (no application created), running the same enrichment as LinkedIn passive capture: Extension search title/company filters, salary extraction, H-1B/body-exclusion scan, and auto-score when configured."""
    from backend.analyzer.h1b_checker import check_job_h1b
    from backend.models.db import Search
    import uuid as _uuid

    # str_field answers 400 for a wrongly typed value the same way the blank
    # checks below answer 400 for an empty one (R4-T1-20).
    title = str_field(body, "title")
    company = str_field(body, "company")
    url = job_link_field(body)
    description = str_field(body, "description") or None
    if not title or not company or not url:
        raise HTTPException(status_code=400, detail="title, company, and url are required")

    # Pull the per-company H-1B median (used by salary fallback) if we know the company.
    comp_obj = find_company_by_name(db, company)

    external_id = make_external_id(company, title, url)
    content_hash = make_content_hash(company, title)

    # Link to the hardcoded "Extension" search (manual Save-to-Job-Feed flow); "Extension LI"
    # is reserved for passive LinkedIn-collections capture so the two flows can have independent configs.
    ext_search = db.query(Search).filter(Search.search_mode == "extension").first()

    # Apply per-search title + company filters (parity with linkedin_extension); rejected jobs
    # are still saved as 'ignored' so dedup keys stick. reject_message is user-facing, filter_reject_reason is the log line.
    filter_reject_reason, reject_message = _extension_rejection(db, ext_search, title, company)

    def sighted(ext_id):
        from backend.scraper._shared.sightings import Seen, report_sightings
        report_sightings(db, [Seen(ext_id, "extension", url=url, description=description,
                                   kept=not filter_reject_reason)], ext_search)

    # Dedup: external_id (URL-based) first, then the posting its link names, then content_hash
    # (company+title) for cross-source catches where the same job was saved via a different URL.
    existing = _known_posting(db, external_id, content_hash, url)
    if existing:
        if existing.status == "skip":
            existing.status = "new"
        # Backfill description if missing — share salary fallback shape with insert path.
        if description and not existing.description:
            existing.description = description
            from backend.analyzer.h1b_checker import resolve_company_h1b
            _hd = await resolve_company_h1b(db, existing.company or "", allow_live=False)
            apply_salary_to_job(existing, (_hd or {}).get("median_salary"))
            apply_arrangement_to_job(existing)
            apply_location_to_job(existing)
        # A row another search's filters dropped returns to the feed here (sightings.py).
        db.flush()
        sighted(existing.external_id)
        db.commit()
        # The text can prove the row a copy (posting_links.link_described_jobs): answer with
        # the posting the feed keeps, as _known_posting does for a copy found by its link.
        kept = _posting_kept(db, existing)
        if kept is not existing:
            existing = kept
            if existing.status == "skip":
                existing.status = "new"
                db.commit()
        # `saved` is the field the extension reads — a row sitting at `ignored` never
        # reaches the feed, and re-saving it will not change that.
        out = {"id": str(existing.id), "company": existing.company, "title": existing.title,
               "new": False, "saved": existing.status != "ignored", "status": existing.status}
        if existing.status == "ignored":
            out["reason"] = "already saved earlier and filtered out then — it stays out of the feed"
        return out

    job = Job(
        external_id=external_id,
        content_hash=content_hash,
        company=company,
        title=title,
        url=url,
        description=description,
        source="extension",
        search_id=ext_search.id if ext_search else None,
        status="new",
    )

    # H-1B + body-exclusion scan, then salary (reuses the cache median that
    # check_job_h1b stashes). `check_job_h1b` already sets job.h1b_verdict.
    try:
        await check_job_h1b(job, db)
    except Exception as e:
        logger.warning(f"save-from-extension: analysis failed for '{title}' @ '{company}': {e}")

    if description:
        apply_salary_to_job(job, getattr(job, "_h1b_median", None))
    apply_arrangement_to_job(job)
    apply_location_to_job(job)

    # Skip flagged jobs OR jobs that hit the search-filter set.
    if filter_reject_reason:
        logger.info(f"save-from-extension: filtered — '{title}' @ '{company}' — {filter_reject_reason}")
        mark_ignored(job, "filter")
    elif job.h1b_jd_flag:
        _phrase = getattr(job, "_h1b_matched_phrase", None) or "?"
        logger.info(f"save-from-extension: skipping (body exclusion) — '{title}' @ '{company}' — phrase: {_phrase!r}")
        mark_ignored(job, "body")
        reject_message = f"description matched the excluded phrase '{_phrase}'"

    db.add(job)
    db.flush()
    sighted(external_id)
    db.commit()
    db.refresh(job)

    if job.status == "ignored" and job.ignored_reason == "copy" and job.duplicate_of:
        # Its text proved it a posting the feed has under another link: answer with that one.
        original = db.query(Job).filter(Job.id == job.duplicate_of).first()
        if original is not None:
            if original.status == "skip":
                original.status = "new"
                db.commit()
            return {"id": str(original.id), "company": original.company, "title": original.title,
                    "new": False, "saved": True, "status": original.status}

    # Auto-score chain — fire only for kept jobs and only when the extension search
    # opted in via auto_scoring_depth. Same pattern as the LinkedIn import endpoint.
    if (
        job.status == "new"
        and ext_search is not None
        and ext_search.auto_scoring_depth in ("light", "full")
    ):
        try:
            from backend.analyzer.cv_scorer import score_single_job
            launch_background(
                "analyze_job",
                score_single_job,
                trigger="manual",
                scope_key=f"{job.id}:extension",
                target_job_id=_uuid.UUID(str(job.id)),
                meta={
                    "resume_names": _score_resume_names(db, job),
                    "depth": ext_search.auto_scoring_depth,
                },
                func_kwargs={"job_id": str(job.id), "depth": ext_search.auto_scoring_depth},
            )
        except JobAlreadyRunningError:
            pass
        except Exception as e:
            logger.warning(f"save-from-extension: auto-score launch failed for {job.id}: {e}")

    out = {
        "id": str(job.id),
        "company": job.company,
        "title": job.title,
        "new": True,
        # The row is always written (the dedup keys have to stick), but `saved`
        # says whether it actually reached the feed.
        "saved": job.status == "new",
        "status": job.status,
        "h1b_jd_flag": bool(job.h1b_jd_flag),
    }
    if job.status == "ignored":
        out["reason"] = reject_message or "filtered out by your Extension search rules"
    return out


# Statuses a hand-added feed job may start at. `applied` is not one of them:
# POST /applications owns that path and writes the Application row with it.
MANUAL_JOB_STATUSES = {"new", "saved"}


@router.post("/manual")
def create_manual_job(body: dict, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Add one job to the feed by hand (Log-application modal, statuses new/saved), with no application attached; an already-known posting keeps the status it has and is returned with created=false."""
    title = str_field(body, "title")
    company = str_field(body, "company")
    url = job_link_field(body)
    status = str_field(body, "status") or "new"
    if not title or not company or not url:
        raise HTTPException(status_code=400, detail="title, company, and url are required")
    if status not in MANUAL_JOB_STATUSES:
        raise HTTPException(status_code=400,
                            detail=f"status must be one of {sorted(MANUAL_JOB_STATUSES)}")

    # Same two-layer dedup as save-from-extension: external_id (URL), then
    # content_hash (company+title) for the same posting reached by another URL.
    external_id = make_external_id(company, title, url)
    content_hash = make_content_hash(company, title)
    existing = _known_posting(db, external_id, content_hash, url)
    if existing:
        # Report the row, change nothing: an `applied` or `ignored` posting must
        # not fall back to `new` because the user pasted its URL a second time.
        return {"id": str(existing.id), "created": False, "status": existing.status}

    job = Job(
        external_id=external_id,
        content_hash=content_hash,
        company=company,
        title=title,
        url=url,
        source="manual",   # same marker the hand-logged application path uses
        status=status,
        location=str_field(body, "location") or None,
        # `saved` and status='saved' move together everywhere else in the feed.
        saved=(status == "saved"),
        seen=True,         # the user typed this row in; it is not an unseen find
    )
    # A hand-added job has to answer the feed's Location and Work filters like any
    # other. There is no description yet, so only the title and a typed-in
    # location can say anything; the background fetch below covers the rest.
    apply_arrangement_to_job(job)
    apply_location_to_job(job)
    db.add(job)
    db.commit()
    db.refresh(job)

    # The enrichment the hand-logged application path runs: without it the first
    # score, tailor or cover letter pays for the fetch.
    from backend.api.routes_applications import _cache_job_page, _fetch_and_store_description
    background_tasks.add_task(_cache_job_page, str(job.id), url)
    background_tasks.add_task(_fetch_and_store_description, str(job.id), url)

    return {"id": str(job.id), "created": True, "status": job.status}


# Column types for the fields both job writers accept. Without this a
# `{"saved": "banana"}` reaches the driver and 500s (R4-T1-11); `status` stays a
# free string on purpose (the feed invents statuses like "ignored").
_JOB_UPDATE_TYPES = {"seen": bool, "saved": bool, "status": str, "ignored_reason": str}
_IGNORED_REASONS = ("filter", "body", "copy", "country")     # dedup.mark_ignored


def _validate_job_updates(updates: dict, allowed: set) -> None:
    """400 on a value whose type the column cannot hold. Keys outside the
    allow-list are ignored here — they are dropped silently downstream."""
    for key, value in updates.items():
        if key not in allowed:
            continue
        expected = _JOB_UPDATE_TYPES.get(key)
        if expected is None or value is None:
            continue
        if expected is bool:
            if not isinstance(value, bool):
                raise HTTPException(status_code=400,
                                    detail=f"{key} must be true or false")
        elif not isinstance(value, expected):
            raise HTTPException(status_code=400,
                                detail=f"{key} must be a string")
        elif key == "ignored_reason" and value not in _IGNORED_REASONS:
            raise HTTPException(status_code=400,
                                detail=f"ignored_reason must be one of {', '.join(_IGNORED_REASONS)}")


def _set_by_user(job, updates: dict) -> dict:
    """Set the fields the user changed; returns what they were, for an undo.

    A status set by hand is the user's own from then on: without the reason a filter left there,
    no later search takes an Ignored job for one a filter dropped and returns it to the feed
    (sightings.py). So `ignored_reason` is part of what is returned, and an undo that sends it
    back with the status `ignored` makes the job the filter's again."""
    before = {}
    for key in ("status", "seen", "saved"):
        if key in updates:
            before[key] = getattr(job, key)
            setattr(job, key, updates[key])
    if "status" in updates:
        if job.ignored_reason:
            before["ignored_reason"] = job.ignored_reason
        job.ignored_reason = updates.get("ignored_reason") if job.status == "ignored" else None
    return before


@router.post("/bulk-update")
def bulk_update_jobs(body: dict, db: Session = Depends(get_db)):
    """Bulk update multiple jobs at once (status, seen, saved); returns {"updated": count, "not_found": [<ids>], "previous": {<id>: {<key>: <old value>}}} so the frontend can reconcile stale client-side selections and a caller can undo the change by sending each job's old values back. They hold `ignored_reason` when the job was one the filters had ignored."""
    import uuid as _uuid
    job_ids = body.get("job_ids") or []
    updates = body.get("updates") or {}
    if not isinstance(job_ids, (list, tuple)):
        raise HTTPException(status_code=422, detail="job_ids must be a list")
    if not isinstance(updates, dict):
        raise HTTPException(status_code=422, detail="updates must be an object")
    _validate_job_updates(updates, set(_JOB_UPDATE_TYPES))
    count = 0
    not_found: list[str] = []
    previous: dict[str, dict] = {}  # id -> the values before this call, for an undo
    for job_id in job_ids:
        # A non-uuid used to raise DataError mid-loop, so the whole batch aborted
        # with a bare 404 and every valid id in it was silently dropped
        # (R4-T1-12). Report it alongside the ids that simply do not exist.
        try:
            parsed = _uuid.UUID(str(job_id))
        except (ValueError, AttributeError, TypeError):
            not_found.append(str(job_id))
            continue
        job = db.query(Job).filter(Job.id == parsed).first()
        if job:
            previous[str(job.id)] = _set_by_user(job, updates)
            count += 1
        else:
            not_found.append(str(job_id))
    db.commit()
    return {"updated": count, "not_found": not_found, "previous": previous}


@router.get("/{job_id}")
def get_job(job_id: str, db: Session = Depends(get_db)):
    from backend.models.db import Resume
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    tailored = db.query(Resume.id).filter(
        Resume.job_id == job.id, Resume.is_base == False
    ).order_by(Resume.updated_at.desc()).first()
    import backend.job_monitor as _mon
    running = [r for r in _mon.visible_running() if r.target_job_id == job.id]
    return _job_to_dict(
        job,
        tailored_resume_id=tailored[0] if tailored else None,
        in_flight=[r.job_type for r in running],
        in_flight_detail=[{"job_type": r.job_type, "meta": r.meta} for r in running],
        also_on=_also_on(db, [job.id]).get(job.id, []),
        same_role_skipped=_skipped_roles(db, [job]).get(job.id),
        copy_of=_copy_origins(db, [job]).get(job.id),
        facts=_feed_facts(db, [job])[job.id],
    )


@router.patch("/{job_id}")
async def update_job(job_id: str, updates: dict, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    # Must be async — launch_background() uses asyncio.create_task(), which needs a running
    # event loop; a sync endpoint's threadpool has none, so the task would silently never start.
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    _validate_job_updates(updates, set(_JOB_UPDATE_TYPES))
    previous = _set_by_user(job, updates)
    db.commit()

    # Trigger CV scoring when job is saved (respects on_save_action); launched as a tracked
    # op so it shows in /monitor/in-flight + /monitor/finished, driving the dashboard's scoring toasts.
    if updates.get("saved") is True and not job.cv_scores:
        from backend.accounts.settings import get_setting
        on_save = get_setting(db, "on_save_action") or "off"
        if on_save != "off":
            try:
                from backend.analyzer.cv_scorer import score_single_job
                launch_background(
                    "analyze_job",
                    score_single_job,
                    trigger="manual",
                    scope_key=f"{job.id}:on-save",
                    target_job_id=job.id,
                    meta={"resume_names": _score_resume_names(db, job), "depth": on_save},
                    func_kwargs={"job_id": str(job.id), "depth": on_save},
                )
            except JobAlreadyRunningError:
                pass  # already scoring this job — the save itself still succeeds
            except Exception as e:
                logger.warning(f"on-save auto-score launch failed for {job.id}: {e}")

    # "Applied" is a compound action that can create an Application and a Company alongside
    # the status change; report what it created so the Feed's Undo can reverse all of it.
    created_application_id = None
    created_company_id = None

    if updates.get("status") == "applied":
        if job_link(job) and not job.has_cached_page:
            from backend.api.routes_applications import _cache_job_page
            background_tasks.add_task(_cache_job_page, str(job.id), job_link(job))

        from backend.models.db import Application
        from datetime import datetime, timezone
        existing_app = db.query(Application).filter(Application.job_id == job.id).first()
        if not existing_app:
            app = Application(job_id=job.id, status="applied",
                              status_transitions=[{"from": None, "to": "applied", "at": datetime.now(timezone.utc).isoformat(), "source": "ui"}])
            db.add(app)
            from backend import submitted
            submitted.record(db, app, submitted.tailored_copy(db, job.id))
            db.commit()
            created_application_id = str(app.id)

        if job.company and job.company.strip():
            from backend.models.db import Company
            from backend.accounts.settings import default_resume_ids
            from backend.models.db import find_company_by_name
            existing_co = find_company_by_name(db, job.company.strip())
            if not existing_co:
                new_co = Company(
                    name=job.company.strip(), tier=None, active=False, playwright_enabled=False,
                    selected_resume_ids=default_resume_ids(db), resumes_chosen=False,
                )
                db.add(new_co)
                db.commit()
                created_company_id = str(new_co.id)
                from backend.analyzer.h1b_checker import fetch_h1b_for_company_id
                background_tasks.add_task(fetch_h1b_for_company_id, str(new_co.id))

    # The same tailored copy as GET /jobs/{id} names; without it the reply said that a
    # job with a tailored copy had none.
    from backend.models.db import Resume
    tailored = db.query(Resume.id).filter(
        Resume.job_id == job.id, Resume.is_base == False  # noqa: E712
    ).order_by(Resume.updated_at.desc()).first()
    result = _job_to_dict(job, tailored_resume_id=tailored[0] if tailored else None,
                          facts=_feed_facts(db, [job])[job.id])
    result["created_application_id"] = created_application_id
    result["created_company_id"] = created_company_id
    result["previous"] = previous     # what an undo sends back, as in bulk-update
    return result


@router.post("/cache-applied")
def cache_applied_jobs(background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Cache pages for all applied jobs that don't have a cached page yet."""
    jobs = db.query(Job).filter(
        Job.status == "applied",
        Job.url.isnot(None),
        Job.cached_page_html.is_(None),
    ).all()

    for job in jobs:
        from backend.api.routes_applications import _cache_job_page
        background_tasks.add_task(_cache_job_page, str(job.id), job_link(job))

    return {"queued": len(jobs)}


def _reader_html(body_html: str, meta: str) -> str:
    """Wrap cleaned posting HTML in the shared reader shell (used by the cached-page and live-page endpoints)."""
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
         max-width: 800px; margin: 0 auto; padding: 24px 32px; line-height: 1.7; color: #1a1a1a;
         font-size: 15px; }}
  h1 {{ font-size: 1.5em; margin-top: 1.5em; margin-bottom: 0.5em; color: #111; }}
  h2 {{ font-size: 1.3em; margin-top: 1.4em; margin-bottom: 0.4em; color: #222; }}
  h3, h4, h5, h6 {{ font-size: 1.1em; margin-top: 1.2em; margin-bottom: 0.3em; color: #333; }}
  p {{ margin: 0.6em 0; }}
  ul, ol {{ padding-left: 1.5em; margin: 0.5em 0; }}
  li {{ margin-bottom: 0.4em; }}
  a {{ color: #2563eb; text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  table {{ border-collapse: collapse; width: 100%; margin: 1em 0; }}
  td, th {{ border: 1px solid #e5e7eb; padding: 8px 12px; text-align: left; }}
  th {{ background: #f9fafb; font-weight: 600; }}
  blockquote {{ border-left: 3px solid #d1d5db; padding-left: 1em; color: #4b5563; margin: 1em 0; }}
  pre, code {{ background: #f3f4f6; padding: 2px 6px; border-radius: 3px; font-size: 0.9em; }}
  hr {{ border: none; border-top: 1px solid #e5e7eb; margin: 1.5em 0; }}
  .cache-meta {{ color: #9ca3af; font-size: 12px; border-bottom: 1px solid #f3f4f6; padding-bottom: 12px; margin-bottom: 16px; }}
</style></head><body>
<div class="cache-meta">{meta}</div>
{body_html}
</body></html>"""


_READER_CSP = {"Content-Security-Policy": "sandbox; default-src 'unsafe-inline'; style-src 'unsafe-inline'"}


@router.get("/{job_id}/cached-page")
def get_cached_page(job_id: str, db: Session = Depends(get_db)):
    """Return the cached page as clean, readable HTML."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if not job.cached_page_html:
        raise HTTPException(status_code=404, detail="No cached page available")
    cached_at = job.page_cached_at.strftime("%b %d, %Y") if job.page_cached_at else "Unknown"
    return HTMLResponse(content=_reader_html(job.cached_page_html, f"Cached on {cached_at}"), headers=_READER_CSP)


@router.post("/{job_id}/open-check")
async def open_check(job_id: str, force: bool = False, db: Session = Depends(get_db)):
    """Is the posting still open (scraper/_shared/still_open.py)? Answered from the last check
    when it is under a day old, unless `force`. Never changes the job or an application."""
    from backend.scraper._shared.still_open import ensure_checked
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return await ensure_checked(db, job, force=force)


@router.get("/{job_id}/frame-check")
async def frame_check(job_id: str, db: Session = Depends(get_db)):
    """Report whether the posting can be embedded in an iframe without the extension; blocks only on a confident framing signal (X-Frame-Options or a CSP frame-ancestors directive) on a successful fetch, and treats a fetch error as embeddable so the feed still tries the live preview."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if not job_link(job):
        return {"embeddable": False}
    from backend.scraper._shared.url_safety import safe_get, UnsafeURLError
    try:
        resp = await safe_get(job_link(job), timeout=12, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        })
        xfo = (resp.headers.get("x-frame-options") or "").strip()
        csp = (resp.headers.get("content-security-policy") or "").lower()
        blocked = bool(xfo) or ("frame-ancestors" in csp)
        return {"embeddable": not blocked}
    except UnsafeURLError:
        return {"embeddable": False}
    except Exception:
        return {"embeddable": True}   # unknown — let the browser try the live frame


def _inject_base(raw_html: str, url: str) -> str:
    """Return the page's own HTML with a <base href> so its relative CSS/images/links resolve against the source, with its embedded CSP <meta> stripped (would otherwise block the render); scripts are neutered by the iframe sandbox, not here."""
    import re
    import html as _html
    raw_html = re.sub(
        r'<meta[^>]+http-equiv=["\']?content-security-policy["\']?[^>]*>',
        '', raw_html, flags=re.IGNORECASE)
    base_tag = f'<base href="{_html.escape(url, quote=True)}">'
    m = re.search(r'<head[^>]*>', raw_html, flags=re.IGNORECASE)
    if m:
        return raw_html[:m.end()] + base_tag + raw_html[m.end():]
    return base_tag + raw_html


@router.get("/{job_id}/live-page")
async def get_live_page(job_id: str, db: Session = Depends(get_db)):
    """Fetch the posting from the backend (SSRF-guarded) and return its own HTML so the feed can show the real page even when the extension isn't stripping X-Frame-Options; warms the cached_page_* columns as a side effect."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if not job_link(job):
        raise HTTPException(status_code=404, detail="No posting URL captured for this job")

    from backend.scraper._shared.url_safety import safe_get, UnsafeURLError
    from backend.api.routes_applications import _extract_clean_content
    try:
        resp = await safe_get(job_link(job), timeout=20, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        })
        resp.raise_for_status()
        raw = resp.text[:2_000_000]
    except UnsafeURLError:
        raise HTTPException(status_code=400, detail="URL not allowed")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not fetch posting: {e}")
    if not (raw or "").strip():
        raise HTTPException(status_code=502, detail="Posting returned no content")
    # Probe: is there real server-rendered content, or a client-side app shell? JS-rendered
    # postings come back near-empty (just a spinner without scripts) — treat that as a failure.
    clean_html, text = _extract_clean_content(raw)
    if len((text or "").strip()) < 200:
        raise HTTPException(status_code=502, detail="Posting is rendered client-side — needs the extension")
    # warm the cache with cleaned text for scoring; never overwrite an existing snapshot
    if not job.cached_page_html and clean_html:
        try:
            job.cached_page_html = clean_html
            job.cached_page_text = text
            db.commit()
        except Exception:
            db.rollback()
    return HTMLResponse(content=_inject_base(raw, str(resp.url)), headers=_READER_CSP)


def _normalize_report(report, best_cv):
    """Ensure scoring_report is always in nested {cv_name: report} format."""
    if not report:
        return None
    # Already nested format: check if any value is a dict with 'summary'
    if isinstance(report, dict) and "summary" not in report:
        return report
    # Flat format: wrap in {cv_name: report}
    if isinstance(report, dict) and "summary" in report:
        report = dict(report)
        cv_name = report.pop("scored_with", best_cv or "Unknown")
        return {cv_name: report}
    return report


def _also_on(db, job_ids) -> dict:
    """{job id: [{"source", "url", "location"}, ...]}: where else each posting was found (its
    duplicates, scraper/_shared/posting_links.py), one entry per source and link, oldest first."""
    if not job_ids:
        return {}
    rows = (db.query(Job.duplicate_of, Job.source, Job.url, Job.location)
            .filter(Job.duplicate_of.in_(job_ids))
            .order_by(Job.discovered_at.asc()).all())
    out: dict = {}
    for original, source, url, location in rows:
        entry = {"source": source, "url": url, "location": location}
        if entry not in out.setdefault(original, []):
            out[original].append(entry)
    return out


def _copy_origins(db, jobs) -> dict:
    """{job id: {"id", "location", "source"}}: the original a copy belongs to (posting_links.py)."""
    want = {j.duplicate_of for j in jobs if getattr(j, "duplicate_of", None)}
    if not want:
        return {}
    found = {i: (loc, src) for i, loc, src in
             db.query(Job.id, Job.location, Job.source).filter(Job.id.in_(list(want))).all()}
    return {j.id: {"id": str(j.duplicate_of), "location": found[j.duplicate_of][0], "source": found[j.duplicate_of][1]}
            for j in jobs if getattr(j, "duplicate_of", None) in found}


def _matched_by(db, job_ids) -> dict:
    """{job id: [{source, search_id, search_name, query, first_seen_at, last_seen_at, times_seen}]}:
    the searches and terms that found each job, first one first, in one query. What found a copy the
    feed hides counts for the job it repeats."""
    if not job_ids:
        return {}
    from backend.models.db import JobSighting, Search
    rows = (db.query(JobSighting.source, JobSighting.search_id, Search.name, JobSighting.query,
                     JobSighting.first_seen_at, JobSighting.last_seen_at, JobSighting.times_seen,
                     Job.id, Job.duplicate_of, Job.status)
            .join(Job, Job.id == JobSighting.job_id)
            .outerjoin(Search, Search.id == JobSighting.search_id)
            .filter(or_(Job.id.in_(job_ids), Job.duplicate_of.in_(job_ids))).all())
    wanted, out = set(job_ids), {}
    for source, search_id, name, query, first, last, times, job_id, original, status in rows:
        for target in {job_id, original if status in _COPIES else None} & wanted:
            key = (source, search_id, query)
            entry = out.setdefault(target, {}).get(key)
            if entry is None:
                out[target][key] = {"source": source, "search_id": str(search_id) if search_id else None,
                                    "search_name": name, "query": query, "first_seen_at": first,
                                    "last_seen_at": last, "times_seen": times or 1}
                continue
            entry["first_seen_at"] = min(filter(None, (entry["first_seen_at"], first)), default=None)
            entry["last_seen_at"] = max(filter(None, (entry["last_seen_at"], last)), default=None)
            entry["times_seen"] += times or 1
    for target, entries in out.items():
        ordered = sorted(entries.values(), key=lambda e: (e["first_seen_at"] is None, str(e["first_seen_at"]),
                                                          e["source"] or "", e["query"] or ""))
        out[target] = [{**e, "first_seen_at": _iso(e["first_seen_at"]), "last_seen_at": _iso(e["last_seen_at"])}
                       for e in ordered]
    return out


def _possible_copies(db, jobs) -> dict:
    """{job id: {"id", "title", "company", "location", "requisition_id", "status"}}: the job each
    one may repeat (`_is_possible_copy`)."""
    want = {j.duplicate_of for j in jobs if _is_possible_copy(j)}
    if not want:
        return {}
    found = {o.id: {"id": str(o.id), "title": o.title, "company": o.company, "location": o.location,
                    "requisition_id": o.requisition_id, "status": o.status}
             for o in db.query(Job.id, Job.title, Job.company, Job.location, Job.requisition_id, Job.status)
             .filter(Job.id.in_(list(want))).all()}
    return {j.id: found[j.duplicate_of] for j in jobs if _is_possible_copy(j) and j.duplicate_of in found}


def _feed_facts(db, jobs) -> dict:
    """{job id: what `_job_to_dict` shows that is not on the row itself}: who found it, its score
    state, the job it may repeat. A fixed number of queries for a page of any size."""
    matched, copies, stale = _matched_by(db, [j.id for j in jobs]), _possible_copies(db, jobs), _stale_reasons(db, jobs)
    scoring = _being_scored()
    return {j.id: {"matched_by": matched.get(j.id, []), "possible_copy_of": copies.get(j.id),
                   "score_state": _score_state(j, scoring, stale.get(j.id)),
                   "stale": stale.get(j.id) or {}} for j in jobs}


def _score_state(j, scoring, stale=None) -> str:
    """unscored | scoring | failed | scored | stale | skipped, as `_score_state_case` has it."""
    running, claimed = scoring
    if j.id in running:
        return "scoring"
    if j.score_error is not None:
        return "failed"      # the last attempt; scores of an earlier one are still served
    if j.best_cv_score is not None:
        return "stale" if _is_stale(j, stale) else "scored"
    if isinstance(j.cv_scores, dict) and "_skipped" in j.cv_scores:
        return "skipped"     # nothing to score: the posting has no text
    return "scoring" if j.id in claimed else "unscored"


def _iso(when) -> Optional[str]:
    return when.isoformat() if when else None


def _pay(j) -> Optional[dict]:
    """The pay as stated, in its own currency and period; an unknown part is null. Without one, the
    yearly US dollars a source gave; never an estimate."""
    if j.pay_min is None and j.pay_max is None:
        if _salary_state(j) != "posted":
            return None
        return {"min": j.salary_min, "max": j.salary_max, "currency": "USD", "period": "year"}
    whole = lambda v: int(v) if v is not None and float(v).is_integer() else v  # noqa: E731
    return {"min": whole(j.pay_min), "max": whole(j.pay_max), "currency": j.pay_currency, "period": j.pay_period}


def _skipped_roles(db, jobs) -> dict:
    """{job id: {"id", "location"}}: the job the user skipped that is the same role as this one
    in another place (posting_links.py `same_role_as`)."""
    want = {j.same_role_as for j in jobs if getattr(j, "same_role_as", None)}
    if not want:
        return {}
    found = {i: loc for i, loc in db.query(Job.id, Job.location).filter(Job.id.in_(list(want))).all()}
    return {j.id: {"id": str(j.same_role_as), "location": found[j.same_role_as]}
            for j in jobs if getattr(j, "same_role_as", None) in found}


def _job_to_dict(j: Job, tailored_resume_id=None, in_flight: list[str] | None = None,
                 in_flight_detail: list[dict] | None = None, names: dict | None = None,
                 also_on: list | None = None, same_role_skipped: dict | None = None,
                 copy_of: dict | None = None, facts: dict | None = None) -> dict:
    """`names` is {résumé id: name} for the account (score_keys.resume_names), loaded once by a
    list caller; a single job loads it itself. `facts` is the job's entry of `_feed_facts`."""
    from backend.analyzer.score_keys import display, resume_names
    from backend.analyzer.score_meta import score_meta_view
    if names is None:
        from sqlalchemy.orm import object_session
        sess = object_session(j)
        names = resume_names(sess) if sess is not None else {}
    # Stored by résumé id, served by the résumé's current name (score_keys.py).
    scores, report, best_cv = display(j.cv_scores or {}, j.scoring_report, j.best_cv,
                                      j.cv_score_names, names)
    # `_skipped: true` marks a job without text; as a bool it would count as a score of 1
    numeric_scores = [v for v in scores.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    best_score = max(numeric_scores) if numeric_scores else 0
    facts = facts or {"matched_by": [], "possible_copy_of": None, "stale": {},
                      "score_state": _score_state(j, (set(), set()))}
    return {
        "id": str(j.id),
        "external_id": j.external_id,
        "company": j.company,
        "title": j.title,
        "url": j.url,
        # The employer's own posting when `url` is a job board listing (posting_links.py).
        "apply_url": j.apply_url,
        "posting_key": j.posting_key,
        "duplicate_of": str(j.duplicate_of) if j.duplicate_of else None,
        # Other sources that found this posting; empty for a duplicate itself.
        "also_on": also_on or [],
        "link_kind": j.link_kind,
        "open_state": j.open_state,
        "open_reason": j.open_reason,
        "open_checked_at": j.open_checked_at.isoformat() if j.open_checked_at else None,
        # where the application goes (link_kinds.apply_target; the open check adds apply_reason)
        "apply_ats": j.apply_ats,
        "ats": j.apply_ats,
        "needs_account": j.needs_account,
        "needs_linkedin_session": j.apply_ats in ("linkedin_easy_apply", "linkedin_offsite"),
        "link": job_link(j),   # the employer's link when there is one: what Open opens
        "same_role_skipped": same_role_skipped,
        "copy_kind": j.copy_kind,
        "copy_of": copy_of,
        # The feed keeps both when they may be two openings (another requisition number).
        "possible_copy_of": facts["possible_copy_of"],
        # The searches and terms that found it; `search_id` below is only the first.
        "matched_by": facts["matched_by"],
        "matched_by_count": len(facts["matched_by"]),
        "source": j.source,
        "search_id": str(j.search_id) if j.search_id else None,
        "description": j.description,
        "location": j.location,
        "remote": j.remote,
        # The set, so the feed can show every arrangement a posting offers.
        "arr_remote": j.arr_remote,
        "arr_hybrid": j.arr_hybrid,
        "arr_onsite": j.arr_onsite,
        "salary_min": j.salary_min,
        "salary_max": j.salary_max,
        "salary_source": j.salary_source,
        # posted | estimated | unknown: an H-1B filings median ("lca_estimate") is not posted pay
        "salary_state": _salary_state(j),
        "pay": _pay(j),
        "employment_types": (j.employment_type or "").split(",") if j.employment_type else [],
        "posted_at": _iso(j.posted_at),
        "closes_at": _iso(j.closes_at),
        "requisition_id": j.requisition_id,
        "clearance": {"level": j.clearance, "evidence": j.clearance_evidence} if j.clearance else None,
        "benefits_evidence": j.benefits_evidence,
        "h1b_company_lca_count": j.h1b_company_lca_count,
        "h1b_company_approval_rate": j.h1b_company_approval_rate,
        "h1b_jd_flag": j.h1b_jd_flag,
        "h1b_jd_snippet": j.h1b_jd_snippet,
        "h1b_verdict": j.h1b_verdict,
        "cv_scores": scores,
        "best_cv": best_cv,
        "scoring_report": _normalize_report(report, best_cv),
        "best_score": best_score,
        "score_state": facts["score_state"],
        "score_error": j.score_error,
        # Per résumé, named as in `cv_scores`: the depth, model and time of its score, whether its
        # report belongs to it (`report_current`) and why it is out of date (`stale`).
        "score_meta": score_meta_view(None, j, stale=facts["stale"], names=names),
        "has_cached_page": bool(j.has_cached_page),
        "page_cached_at": j.page_cached_at.isoformat() if j.page_cached_at else None,
        "seen": j.seen,
        "saved": j.saved,
        "status": j.status,
        "discovered_at": j.discovered_at.isoformat() if j.discovered_at else None,
        "has_tailored_resume": tailored_resume_id is not None,
        "tailored_resume_id": str(tailored_resume_id) if tailored_resume_id else None,
        "in_flight": in_flight or [],
        # Same ops as in_flight, with the run's meta (which résumés a score covers,
        # which base a tailor copies from).
        "in_flight_detail": in_flight_detail or [],
    }
