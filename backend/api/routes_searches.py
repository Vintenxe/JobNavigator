"""Search config CRUD endpoints."""
import asyncio
import logging
import uuid
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from backend.countries import (DEFAULT_COUNTRY, normalize_country,
                               split_country_suffix, supported_countries)
from backend.models.db import get_db, Search, ScrapeLog, Job, JobSighting, is_acknowledged
from backend.accounts.owned import get_owned_or_404
from backend.accounts.settings import get_setting
from backend.api.routes_companies import _CompanyInputError, _checked_resume_ids
from backend.redact import scrub
from backend.scraper import query_plan, search_modes as _modes, source_options
from backend.scraper._shared import cooldown, run_control
from backend.scraper._shared.errors import clean_error_text
from backend.scraper._shared.filters import include_hit

logger = logging.getLogger("jobnavigator.routes_searches")

# What each mode is lives in backend/scraper/search_modes.py (R30 I-02). The two seeded
# browser-extension searches ("Extension"/"Extension LI") have no scraper and must not be
# deleted — jobs arrive by push; PATCH stays open for the editor's filters.
EXTENSION_MODES = _modes.EXTENSION_MODES

router = APIRouter(prefix="/searches", tags=["searches"])

# In-memory store for async test results, each tagged with the account that started it
# (MT-4): run_id -> {"status": "running"|"done", "result": ..., "account": "<uuid>"}.
_test_results: dict[str, dict] = {}


# One background Test in flight per search and account (R30 S-07). An Apify Test is a paid
# run (one actor run per board), and the dashboard's confirm dialog is no guard against a
# double click, a second tab or a scripted client. Keyed like a job_monitor run
# ("search_test:<search id>", plus "@<account>" for a member, so another account's Test of
# its own search never blocks this one); the value is the Test's run_id.
_tests_in_flight: dict[str, str] = {}


def _test_flight_key(search_id) -> str:
    from backend.job_monitor import _make_key, _run_account
    return _make_key("search_test", str(search_id), _run_account("search_test"))


def _account_key() -> Optional[str]:
    from backend.accounts.context import current_account
    acc = current_account.get()
    return str(acc) if acc is not None else None


class SearchCreate(BaseModel):
    name: str
    active: bool = True
    # None = the mode's default (JobSpy's four boards, both LinkedIn collections, else none).
    sources: Optional[list] = None
    search_mode: str = "keyword"
    search_term: Optional[str] = None
    direct_url: Optional[str] = None
    location: str = ""
    country: str = DEFAULT_COUNTRY
    is_remote: Optional[bool] = None
    job_type: str = "fulltime"
    # A keyword search with several terms or employment types, and where it stands in the list;
    # checked by _group_fields, which answers in words the form can show.
    search_terms: Any = None
    job_types: Any = None
    group_budget: Any = None
    category: Any = None
    priority: Any = None
    # The extra filters of a source that has some (backend/scraper/source_options.py).
    source_options: Any = None
    # Optional so the editor can clear the field: an explicit null falls back to
    # the column default on insert (SQLAlchemy applies it for a None value).
    hours_old: Optional[int] = 24
    results_wanted: Optional[int] = 50
    title_include_keywords: list = []
    title_exclude_keywords: list = []
    company_filter: list = []
    company_exclude: list = []
    exclude_active_companies: bool = False
    max_pages: int = 50
    min_fit_score: int = 0
    require_salary: bool = False
    run_interval_minutes: int = 0
    auto_scoring_depth: str = "off"
    # Which résumés its jobs are scored against, as for a company; checked by _resume_picks.
    selected_resume_ids: Any = None


# The filter lists a `brief=1` listing leaves out: often the same long lists on each search.
_BRIEF_DROPPED = ("title_include_keywords", "title_exclude_keywords", "company_filter", "company_exclude")


@router.get("")
def list_searches(brief: bool = False, db: Session = Depends(get_db)):
    searches = db.query(Search).order_by(Search.priority.asc().nullslast(), Search.created_at).all()
    # Latest ScrapeLog per search → surface the most recent run's outcome so the
    # UI can show a live summary/health line (mirrors what /companies does).
    from sqlalchemy import func, and_
    from backend.models.db import ScrapeLog
    latest_sub = (
        db.query(ScrapeLog.search_id, func.max(ScrapeLog.ran_at).label("mx"))
        .filter(ScrapeLog.search_id.isnot(None))
        .group_by(ScrapeLog.search_id).subquery()
    )
    last_log = {
        str(l.search_id): l
        for l in db.query(ScrapeLog).join(
            latest_sub, and_(ScrapeLog.search_id == latest_sub.c.search_id,
                             ScrapeLog.ran_at == latest_sub.c.mx)).all()
    }
    rates = _direct_rates(db)
    waiting = cooldown.waiting(None)
    out = []
    for s in searches:
        row = _search_to_dict(s, last_log.get(str(s.id)), waiting)
        row["direct_rate"] = rates.get(s.id)
        if brief:
            for k in _BRIEF_DROPPED:
                row.pop(k, None)
        out.append(row)
    return out


def _direct_rates(db) -> dict:
    """{search id: {"direct": n, "total": n}}: how many of each search's jobs of the last 90 days
    (filtered ones left out) can be applied to directly: the employer's link, or Easy Apply."""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import case, func
    from backend.models.db import Job
    since = datetime.now(timezone.utc) - timedelta(days=90)
    rows = (db.query(Job.search_id, func.count(Job.id),
                     func.sum(case((Job.link_kind.in_(("direct", "easy_apply")), 1), else_=0)))
            .filter(Job.search_id.isnot(None), Job.status != "ignored", Job.discovered_at >= since)
            .group_by(Job.search_id).all())
    return {sid: {"direct": int(direct or 0), "total": int(total)} for sid, total, direct in rows if total}


@router.get("/source-health")
def source_health():
    """Every board that is left alone after it refused a request (429 / 403), until when and why:
    `{cooldowns: [{source, label, until, reason}]}`. Install-wide: a board sees one client, this
    server; a source asked with the account's own login or key is listed for that account only.
    It names no account, search or term."""
    return {"cooldowns": _cooldown_rows(cooldown.waiting(None))}


def _cooldown_rows(waiting: dict, sources=None) -> list:
    """`sources` None: every board, and of the waits that concern one account its own only. Such
    a key ("usajobs:<hash>", cooldown.own_key) is served as the plain source."""
    from backend.scraper.orchestrator import source_label
    out = []
    for key, entry in sorted(waiting.items()):
        source, _, owner = key.partition(":")
        if key in sources if sources is not None else not owner or key == cooldown.own_key(source):
            out.append({"source": source, "label": source_label(source), "until": entry["until"].isoformat(),
                        "reason": entry["reason"]})
    return out


@router.get("/countries")
def list_countries():
    """The countries Indeed supports, straight from the installed jobspy library, so the search form offers exactly what the scraper accepts."""
    return [{"value": value, "label": label} for value, label in supported_countries()]


@router.get("/query-plan")
def preview_query_plan(sources: str = "", job_types: str = "fulltime",
                       terms: int = Query(1, ge=1, le=query_plan.MAX_TERMS)):
    """What one run of a keyword search with these settings would ask, for the editor to say
    before anything is saved: `{terms, queries, requests, notes, new_jobs_limit}`. `sources` and
    `job_types` are comma-separated. Only the number of terms is taken: no term is needed to
    count, so none reaches an access log. `requests` counts each board of each query;
    `new_jobs_limit` is what a search with several queries adds at most when it sets no limit;
    one query has no limit of its own."""
    from types import SimpleNamespace
    from backend.scraper.sources.jobspy import DEFAULT_GROUP_BUDGET
    boards = [b for b in sources.split(",") if b]
    error = _modes.bad_sources("keyword", boards)
    if error:
        raise HTTPException(status_code=422, detail=error)
    types = _checked(query_plan.normalize_job_types, [t for t in job_types.split(",") if t] or None)
    plan = query_plan.expand(SimpleNamespace(
        search_mode="keyword", sources=boards, search_term=None, job_type=None,
        search_terms=[{"term": str(n), "enabled": True} for n in range(terms)], job_types=types))
    return {"terms": len(plan.terms), "queries": len(plan.queries),
            "requests": sum(len(q.sources) for q in plan.queries), "notes": plan.notes,
            "new_jobs_limit": DEFAULT_GROUP_BUDGET}


@router.get("/apify-boards")
def list_apify_boards():
    """The boards an Apify search can pick, in PRESETS order; the first one is the default for a new search.
    `price_per_1k` (USD, Free plan) and `test_max_usd` (the spend cap a Test run of that board is
    started with) let the Test button name the cost before a paid preview; `max_results` is the
    per-board cap on Results wanted."""
    from backend.scraper.sources.apify import MAX_RESULTS, PREVIEW_LIMIT, PRESETS, charge_cap_usd
    return [{"value": key, "label": p.label, "hint": p.hint, "actor": p.actor,
             "price_per_1k": p.price_per_1k, "test_max_usd": charge_cap_usd(p, PREVIEW_LIMIT),
             "preview_limit": PREVIEW_LIMIT, "max_results": MAX_RESULTS}
            for key, p in PRESETS.items()]


def _writable_mode(key) -> "_modes.SearchMode":
    """The mode a client may create or switch a search to, or 400: a known mode that has a
    scraper. The extension modes belong to the two seeded searches only (R30 P0-02)."""
    mode = _modes.get_mode(key)
    if mode is None:
        known = ", ".join(k for k, m in _modes.SEARCH_MODES.items() if not m.extension)
        raise HTTPException(status_code=400, detail=f"Unknown search mode {key!r}; one of: {known}")
    if mode.extension:
        raise HTTPException(status_code=400,
                            detail=f"{mode.label} searches are built in; they cannot be created or switched to")
    return mode


def _sources_for(key, sources) -> list:
    """`sources` as stored for this mode, or 400: its default when None, checked against the
    mode's board list, and [] for a mode that takes none (R30 P0-03). Apify's own check is
    `_apify_sources`."""
    mode = _modes.get_mode(key)
    if mode is not None and mode.boards == "apify":
        return sources if sources is not None else []
    if mode is None or mode.boards is None:
        return []
    if sources is None:
        return _modes.default_sources(key)
    error = _modes.bad_sources(key, sources)
    if error:
        raise HTTPException(status_code=400, detail=error)
    return list(sources)


def _apify_sources(sources) -> list:
    """The boards of an Apify search, or 400: a non-empty list of Apify board keys only.

    The JobSpy default list (SearchCreate.sources) or a keyword search patched to
    `apify` would otherwise reach the paid source with boards nobody picked."""
    from backend.scraper.sources.apify import PRESETS
    sources = sources if isinstance(sources, list) else []
    unknown = [s for s in sources if s not in PRESETS]
    if not sources or unknown:
        raise HTTPException(
            status_code=400,
            detail="An Apify search needs at least one Apify board from GET /api/searches/apify-boards"
                   + (f"; not Apify boards: {', '.join(map(str, unknown))}" if unknown else ""),
        )
    return sources


def _validated_country(value) -> str:
    """The stored form of a country name, or 400. An unknown name would otherwise reach jobspy and raise mid-scrape."""
    name = normalize_country(value)
    if not name:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown country '{value}' — pick one from GET /api/searches/countries",
        )
    return name


def _validated_location(location, country) -> str:
    """The location text, or 400 when its own country segment names another country.

    The scraper appends the label of `country` to `location`, so the pair must
    agree. It used to fail loudly when it did not: Indeed answered a Canadian
    city on the US site with zero rows. Composed, the same pair becomes a silent
    wrong-country scrape — "Canada" with country "usa" would query "United
    States" and store US rows. The write path refuses the pair instead of
    choosing one side for the user.
    """
    named = split_country_suffix(location)[1]
    if named and named != country:
        raise HTTPException(
            status_code=400,
            detail=f"Location '{location}' names {named}, but Country is {country} "
                   f"— leave the country out of Location, or change Country",
        )
    return location


def _checked_direct_url(value) -> None:
    """422 for an address no source may fetch (not http(s), or a private host)."""
    from backend.scraper._shared.url_safety import UnsafeURLError, check_search_url_syntax
    try:
        check_search_url_syntax(value if value is None or isinstance(value, str) else str(value))
    except UnsafeURLError as e:
        raise HTTPException(status_code=422, detail=f"Search URL: {e}")


# The free text of a search is matched, shown and scrubbed on every load, so it has an end. The
# lists of terms have limits of their own (query_plan). An address is longer than other texts: a
# hiring.cafe link holds every filter, about 700 characters for each place.
MAX_DIRECT_URL = 16_000
_TEXT_LIMITS = {"name": 200, "direct_url": MAX_DIRECT_URL, "search_term": 2000, "location": 200, "job_type": 200,
                "auto_scoring_depth": 200}
_TEXT_LISTS = ("title_include_keywords", "title_exclude_keywords", "company_filter", "company_exclude")
_LIST_TEXT_MAX = 2000


def _checked_lengths(updates: dict, search=None) -> None:
    """422 naming the first field whose text is too long. On a PATCH only a changed value is
    checked: the form sends every field, and a row saved before this check stays editable."""
    for field in (*_TEXT_LIMITS, *_TEXT_LISTS):
        value = updates.get(field)
        if value is None or (search is not None and value == getattr(search, field)):
            continue
        limit = _TEXT_LIMITS.get(field, _LIST_TEXT_MAX)
        texts = value if field in _TEXT_LISTS and isinstance(value, list) else [value]
        if any(isinstance(t, str) and len(t) > limit for t in texts):
            raise HTTPException(status_code=422, detail=f"{field} is too long: at most {limit:,} characters")


def _checked(normalize, value):
    """A normalized group field, or 422 with a text for the user."""
    try:
        return normalize(value)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


def _group_fields(updates: dict, mode, search=None) -> None:
    """Check and settle the fields of a search with several terms, in place.

    `search_terms` / `job_types` win over `search_term` / `job_type`, which mirror their first
    entry. A client that knows only the single fields sends them back on every save: the mirror's
    own value changes nothing, another value means the user typed one term, and replaces the list.
    Only keyword searches have lists; a switch to another mode drops them."""
    for name, normalize in (("group_budget", query_plan.normalize_group_budget),
                            ("category", query_plan.normalize_category),
                            ("priority", query_plan.normalize_priority)):
        if name in updates:
            updates[name] = _checked(normalize, updates[name])
    keyword = mode is not None and mode.key == "keyword"
    switching = search is not None and mode is not None and (search.search_mode or "keyword") != mode.key
    for listed, single, normalize, first in (
            ("search_terms", "search_term", query_plan.normalize_terms, query_plan.primary_term),
            ("job_types", "job_type", query_plan.normalize_job_types, lambda types: types[0])):
        value = _checked(normalize, updates[listed]) if listed in updates else None
        if value and not keyword and not switching:
            raise HTTPException(status_code=422,
                                detail="Several terms or employment types work in keyword searches only")
        if not keyword:
            if listed in updates or (search is not None and getattr(search, listed) is not None):
                updates[listed] = None
        elif value:
            updates[listed], updates[single] = value, first(value)
        elif listed in updates:
            updates[listed] = None
        elif (single in updates and getattr(search, listed, None)
              and (updates[single] or "") != (getattr(search, single) or "")):
            updates[listed] = None


def _source_options(updates: dict, mode, search=None) -> None:
    """Check `source_options` against the mode, in place; a switch to another mode drops them."""
    key = mode.key if mode is not None else None
    if "source_options" in updates:
        updates["source_options"] = _checked(lambda v: source_options.normalize(key, v), updates["source_options"])
    elif getattr(search, "source_options", None) and (search.search_mode or "keyword") != key:
        updates["source_options"] = None


def checked_payload(data: SearchCreate) -> dict:
    """The columns of a new search, or an HTTPException that says what is wrong with it. Shared by
    the form and the configuration import (routes_config.py)."""
    payload = data.model_dump()
    _checked_lengths(payload)
    _checked_direct_url(payload.get("direct_url"))
    mode = _writable_mode(payload.get("search_mode") or "keyword")
    payload["search_mode"] = mode.key
    _group_fields(payload, mode)
    _source_options(payload, mode)
    payload["country"] = _validated_country(payload["country"])
    # Only the modes that send location with country to the board (JobSpy, Apify) check the
    # pair; for the URL-driven modes country means nothing and must not reject a row.
    if mode.uses_country:
        payload["location"] = _validated_location(payload["location"], payload["country"])
    payload["sources"] = _sources_for(mode.key, payload.get("sources"))
    if mode.boards == "apify":
        from backend.scraper.sources.apify import clamp_results
        payload["sources"] = _apify_sources(payload.get("sources"))
        if payload.get("results_wanted") is not None:
            payload["results_wanted"] = clamp_results(payload["results_wanted"])
    if mode.starts_paused and "active" not in data.model_fields_set:
        # A paid source starts paused unless the client asked for an active search, so
        # nothing bills before the user has looked at the boards and Results wanted. One that
        # needs the account's key does too: it can only fail until the key is saved.
        payload["active"] = False
    return payload


def _resume_picks(db, value, stored=()) -> Optional[list]:
    """`selected_resume_ids` as stored (None: the default résumé). The same rule and the same 422
    as a company's; raises _CompanyInputError."""
    return _checked_resume_ids(db, value, stored) or None


@router.post("")
def create_search(data: SearchCreate, db: Session = Depends(get_db)):
    payload = checked_payload(data)
    try:
        payload["selected_resume_ids"] = _resume_picks(db, payload["selected_resume_ids"])
    except _CompanyInputError as e:
        return e.response()
    search = Search(**payload)
    db.add(search)
    db.commit()
    return _search_to_dict(search)


@router.get("/clone-sources")
def search_clone_sources(db: Session = Depends(get_db)):
    """Other accounts' searches for the "Copy from…" picker: `{accounts: [{id, name, color, role, items: [{id, name, search_mode, search_term, term_count, direct_url, location, country, active}]}]}`. Empty `accounts` with a single account; never the caller's own rows; built-in extension searches left out."""
    from backend.accounts import admin
    return admin.search_clone_sources(db)


@router.post("/clone")
def clone_search(body: dict, db: Session = Depends(get_db)):
    """Copy one search of another account (`{source_id}`) into this account, due at once, without that account's résumés. A name clash becomes "<name> (copy)" / "(copy 2)". 409 `needs_two_accounts` / `builtin_search`, 404 `source_not_found` for an own or unknown id."""
    from backend.accounts import admin
    try:
        new_id = admin.clone_search(db, (body or {}).get("source_id"))
    except admin.CloneError as e:
        return JSONResponse(status_code=e.status, content={"detail": e.code, "message": e.message})
    search = db.query(Search).filter(Search.id == new_id).first()
    return _search_to_dict(search)


@router.patch("/{search_id}")
def update_search(search_id: str, updates: dict, db: Session = Depends(get_db)):
    search = db.query(Search).filter(Search.id == search_id).first()
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")

    allowed = {
        "name", "active", "sources", "search_mode", "search_term", "direct_url",
        "location", "country", "is_remote", "job_type", "hours_old", "results_wanted",
        "title_include_keywords", "title_exclude_keywords", "company_filter",
        "company_exclude", "exclude_active_companies", "max_pages", "min_fit_score",
        "require_salary", "auto_scoring_depth", "run_interval_minutes",
        "search_terms", "job_types", "group_budget", "category", "priority", "source_options",
        "selected_resume_ids",
    }
    _checked_lengths(updates, search)
    # Only a changed address: a row saved before this check stays editable.
    if "direct_url" in updates and updates["direct_url"] != search.direct_url:
        _checked_direct_url(updates["direct_url"])
    if "country" in updates:
        updates["country"] = _validated_country(updates["country"])
    current = _modes.get_mode(search.search_mode)
    if "search_mode" in updates:
        wanted = updates["search_mode"] or "keyword"
        if current is not None and current.extension and wanted != search.search_mode:
            raise HTTPException(status_code=400,
                                detail="A built-in extension search keeps its mode")
        if wanted != search.search_mode:
            updates["search_mode"] = _writable_mode(wanted).key
    mode = _modes.get_mode(updates.get("search_mode", search.search_mode)) or current
    switching_mode = updates.get("search_mode", search.search_mode) != search.search_mode
    _group_fields(updates, mode, search)
    _source_options(updates, mode, search)
    # A mode switch resets `sources` to the new mode's default unless the patch sets them:
    # Apify boards must not reach JobSpy, nor JobSpy's boards a mode that takes none (R30 I-03).
    if mode is not None and mode.boards != "apify" and ("sources" in updates or switching_mode):
        updates["sources"] = _sources_for(mode.key, updates.get("sources"))
    # The pair is validated, not one field: a patch may carry either one, and the
    # other keeps its stored value. This runs before the writes, so a rejected
    # patch leaves the row alone.
    if mode is not None and mode.uses_country and ("location" in updates or "country" in updates):
        _validated_location(
            updates.get("location", search.location),
            updates.get("country", search.country) or DEFAULT_COUNTRY,
        )
    if mode is not None and mode.boards == "apify":
        from backend.scraper.sources.apify import clamp_results
        switching = search.search_mode != mode.key
        if switching or "sources" in updates:
            updates["sources"] = _apify_sources(updates.get("sources", search.sources))
        if switching or "results_wanted" in updates:
            rw = updates.get("results_wanted", search.results_wanted)
            if rw is not None:
                updates["results_wanted"] = clamp_results(rw)
    # Switching an existing search to a paid source, or one that needs a key, pauses it too,
    # unless the patch sets `active` itself (same rule as a new one).
    if mode is not None and mode.starts_paused and switching_mode and "active" not in updates:
        updates["active"] = False
    if "selected_resume_ids" in updates:
        try:
            updates["selected_resume_ids"] = _resume_picks(
                db, updates["selected_resume_ids"], stored=search.selected_resume_ids)
        except _CompanyInputError as e:
            return e.response()
    for key, value in updates.items():
        if key in allowed:
            setattr(search, key, value)
    db.commit()
    return _search_to_dict(search)


@router.post("/{search_id}/acknowledge")
def acknowledge_search_warning(search_id: str, db: Session = Depends(get_db)):
    """Mark this search's current scrape warning as seen so /api/health/entities stops counting it until a newer ScrapeLog row appears (muted, not hidden); the two seeded extension searches never scrape, so acknowledging one returns 409, the same guard /run and DELETE use."""
    search = db.query(Search).filter(Search.id == search_id).first()
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    if search.search_mode in EXTENSION_MODES:
        raise HTTPException(
            status_code=409,
            detail="Extension searches have no scrape health to acknowledge — "
                   "jobs arrive from the browser extension",
        )
    from datetime import datetime, timezone
    search.warning_acknowledged_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": str(search.id), "name": search.name,
            "warning_acknowledged_at": search.warning_acknowledged_at.isoformat()}


@router.delete("/{search_id}")
def delete_search(search_id: str, db: Session = Depends(get_db)):
    search = db.query(Search).filter(Search.id == search_id).first()
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    if search.search_mode in EXTENSION_MODES:
        raise HTTPException(
            status_code=409,
            detail="Built-in extension searches cannot be deleted — "
                   "pause it instead to stop importing captured jobs",
        )
    # ScrapeLog.search_id and Job.search_id are plain FKs with no ON DELETE in the
    # live schema, so orphan both instead of deleting them — jobs keep their own company/title, and run history stays readable.
    # A sighting keeps its term and source; its FK is SET NULL, which SQLite does not enforce.
    db.query(JobSighting).filter(JobSighting.search_id == search.id).update(
        {"search_id": None}, synchronize_session=False)
    db.query(ScrapeLog).filter(ScrapeLog.search_id == search.id).update(
        {"search_id": None}, synchronize_session=False)
    db.query(Job).filter(Job.search_id == search.id).update(
        {"search_id": None}, synchronize_session=False)
    db.delete(search)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        logger.error(f"delete_search({search_id}) blocked by a foreign key: {e}")
        raise HTTPException(
            status_code=409,
            detail="Could not delete this search — another record still references it",
        ) from e
    return {"deleted": True}


@router.post("/{search_id}/run", status_code=202)
async def trigger_search(search_id: str, auto_score: bool = None, db: Session = Depends(get_db)):
    """Trigger a single search in the background; returns immediately with a run_id pollable via /api/monitor/active (scope_key = search id); auto_score overrides the search's auto_scoring_depth when set."""
    search = db.query(Search).filter(Search.id == search_id).first()
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    if search.search_mode in EXTENSION_MODES:
        raise HTTPException(
            status_code=409,
            detail="Extension searches have no scraper to run — "
                   "jobs arrive from the browser extension",
        )
    # A keyword source with no term or URL would run, find nothing, and leave the run history
    # at "nothing ran"; say why up front instead.
    from backend.scraper.orchestrator import search_config_error
    config_error = search_config_error(search)
    if config_error:
        raise HTTPException(status_code=409, detail=config_error)
    if getattr(_modes.get_mode(search.search_mode), "paid", False) and _tests_in_flight.get(_test_flight_key(search.id)):
        # A paid Test of this search is still running; a run now would buy the same
        # results a second time (R30 S-07).
        return JSONResponse(status_code=409, content={
            "detail": "test_running",
            "message": f"A Test of “{search.name}” is still running; run it when the Test finishes"})
    from backend.job_monitor import is_running, scheduled_scrape_run
    if run_control.active(search.id) is not None and not (
            is_running("search_run", search_id) or scheduled_scrape_run()):
        # The account's Run all is on this search right now; the other two cases are refused by
        # launch_background below.
        return JSONResponse(status_code=409, content={
            "detail": "search_running", "message": f"“{search.name}” is running already"})
    search_name = search.name

    async def _do():
        from backend.scraper.orchestrator import _run_search_by_id as run_single_search
        result = await run_single_search(search_id, auto_score=auto_score)
        # Never forward scraper exception strings to the client (py/stack-trace-exposure);
        # the real text is already persisted on the ScrapeLog row and logged here.
        if isinstance(result, dict) and result.get("error"):
            logger.warning("Search %s finished with scrape error: %s", search_id, result.get("error"))
        # Returned string becomes JobRun.result_summary (Stats -> Run history), built
        # from the ScrapeLog row the run just wrote so the line and audit row always agree.
        from backend.scraper.orchestrator import summarize_search_run
        return summarize_search_run(search_name, result)

    from backend.job_monitor import (
        launch_background, JobAlreadyRunningError, scheduled_scrape_conflict_response,
    )
    try:
        run_id = launch_background("search_run", _do, trigger="manual",
                                   scope_key=search_id, meta={"search": search_name})
        return {"run_id": run_id, "status": "running", "search_id": search_id, "search": search_name}
    except JobAlreadyRunningError as e:
        logger.info("Search run rejected for %s: %s", search_id, e)
        # QA F6 / R4-01: `scheduled_scrape_running` while the scheduled scrape is live.
        return scheduled_scrape_conflict_response(e)


@router.post("/{search_id}/stop", status_code=202)
def stop_search(search_id: str, db: Session = Depends(get_db)):
    """Stop this search's run, whoever started it (Run, Run all or the schedule). A keyword search
    asks no further term and keeps the jobs it already fetched; any other source is cancelled and
    stores nothing (a paid run is ended at Apify too; what it has billed by then is lost). Returns at once; the run ends a moment later and says "stopped". 409 when the
    search is not running."""
    search = get_owned_or_404(db, Search, search_id)
    control = run_control.active(search.id)
    if control is None:
        from backend.job_monitor import is_running
        run = is_running("search_run", search_id) or is_running("search_run", str(search.id))
        if run is None or not run.waiting:
            return JSONResponse(status_code=409, content={
                "detail": "not_running", "message": f"“{search.name}” is not running"})
        run_control.stop_when_started(search.id, run.run_id)   # queued behind another scrape
    else:
        control.stop()
    return {"status": "stopping", "search_id": str(search.id), "search": search.name}


@router.post("/{search_id}/test")
async def test_search(search_id: str, db: Session = Depends(get_db)):
    """Run a search test: keyword mode runs synchronously and returns results directly, while modes with `background_test` (search_modes.py) launch in the background and return a run_id to poll."""
    search = db.query(Search).filter(Search.id == search_id).first()
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")

    mode = _modes.get_mode(search.search_mode)
    keyword = mode is not None and mode.key == "keyword"
    if keyword:
        # The keyword Test makes no change and costs nothing, but a search that cannot run cannot
        # be tested either: say why now, not in a background result.
        if not [s for s in (search.sources or []) if s != "direct"]:
            raise HTTPException(status_code=400, detail="No JobSpy sources configured")
        config_error = _modes.config_error(search)
        if config_error:
            raise HTTPException(status_code=400, detail=config_error)
        from backend.scraper.sources import jobspy as jobspy_source
        try:
            jobspy_source.jobspy_kwargs(search)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    if mode is not None and (mode.background_test or (keyword and query_plan.expand(search).grouped)):
        flight_key = _test_flight_key(search.id)
        in_flight = _tests_in_flight.get(flight_key)
        if in_flight:
            # The same search's Test is still running: hand back its run_id to poll instead
            # of starting another (for Apify, another paid run).
            return JSONResponse(status_code=409, content={
                "detail": "test_running", "run_id": in_flight,
                "message": f"A Test of “{search.name}” is already running"})
        if mode.paid:
            from backend.job_monitor import is_running
            if is_running("search_run", search_id) or is_running("search_run", str(search.id)):
                return JSONResponse(status_code=409, content={
                    "detail": "search_running",
                    "message": f"“{search.name}” is running now; test it when the run finishes"})
        run_id = str(uuid.uuid4())[:8]
        account = _account_key()

        def _store(status, result):
            _test_results[run_id] = {"status": status, "result": result, "account": account}
        _store("running", None)
        _tests_in_flight[flight_key] = run_id

        # Snapshot search fields needed by the test functions (DB session won't survive across await)
        from backend.models.db import SessionLocal
        async def _run_test():
            test_db = SessionLocal()
            try:
                test_search_obj = test_db.query(Search).filter(Search.id == search_id).first()
                if not test_search_obj:
                    _store("done", {"error": "Search not found"})
                    return
                from backend.scraper.orchestrator import left_alone
                reason = left_alone(test_search_obj)
                if reason:      # a Test asks a board that has just refused no more than a run does
                    result = {"search_name": test_search_obj.name, "error": reason,
                              "config": {"mode": mode.key}}
                elif mode.key == "levels_fyi":
                    # levels.fyi's Test lives here (it reuses the scraper's debug pass).
                    result = await _test_levelsfyi_search(test_search_obj, test_db)
                else:
                    import importlib
                    source = importlib.import_module(f"backend.scraper.sources.{mode.module}")
                    result = await source.preview(test_search_obj, test_db)
                _store("done", result)
            except Exception as e:
                logger.error(f"Test run {run_id} failed: {type(e).__name__ if keyword else clean_error_text(e)}")
                # Another source's text is its own; JobSpy's can name the term it asked for.
                _store("done", {"error": "The Test failed; see server logs for details." if keyword else str(e)})
            finally:
                if _tests_in_flight.get(flight_key) == run_id:
                    _tests_in_flight.pop(flight_key, None)
                test_db.close()

        # QA F4 / R1-08: the browser's owner unlock does not ride along into the task.
        from backend.accounts.context import owner_unlocked

        async def _run_test_locked():
            with owner_unlocked(False):
                await _run_test()
        asyncio.create_task(_run_test_locked())
        return JSONResponse(status_code=202, content={"run_id": run_id, "status": "running"})

    if not keyword:
        raise HTTPException(status_code=400, detail="Test is not available for "
                            + (f"{mode.label} searches" if mode else f"search mode {search.search_mode!r}"))
    # One query: answered in this request.
    return await jobspy_source.preview(search, db)


@router.get("/test-result/{run_id}")
async def get_test_result(run_id: str):
    """Poll for async test results. Returns 200 with result when done, 202 while running."""
    entry = _test_results.get(run_id)
    # Another account's run (or an untagged entry) is answered exactly like an unknown id.
    if not entry or entry.get("account") != _account_key():
        raise HTTPException(status_code=404, detail="Test run not found")
    if entry["status"] == "running":
        return JSONResponse(status_code=202, content={"run_id": run_id, "status": "running"})
    result = entry["result"]
    if len(_test_results) > 20:
        oldest = list(_test_results.keys())[:len(_test_results) - 20]
        for k in oldest:
            _test_results.pop(k, None)
    return result


async def _test_levelsfyi_search(search, db):
    """Test a levels.fyi search — scrape via Playwright, return results without saving."""
    import re
    import time
    from backend.scraper.sources.levelsfyi import _scrape_levelsfyi
    from backend.scraper._shared.browser import _get_browser
    from backend.scraper._shared.filters import _apply_company_filters
    if not search.direct_url:
        raise HTTPException(status_code=400, detail="No levels.fyi URL configured")

    start = time.time()
    pw = None
    browser = None
    try:
        import asyncio
        pw, browser = await _get_browser()
        search_max_pages = search.max_pages or 50
        raw_jobs = await _scrape_levelsfyi(search.direct_url, browser=browser, max_pages=search_max_pages)

        # Retry up to 3 times if 0 results (levels.fyi rate-limiting / slow render)
        retry_delays = [10, 20, 30]
        for attempt, delay in enumerate(retry_delays, 1):
            if raw_jobs:
                break
            logger.info(f"levels.fyi test: 0 results, retry {attempt}/3 in {delay}s")
            await asyncio.sleep(delay)
            raw_jobs = await _scrape_levelsfyi(search.direct_url, browser=browser, max_pages=search_max_pages)
    except Exception as e:
        return {
            "search_name": search.name,
            "error": str(e),
            "config": {
                "mode": "levels_fyi",
                "url": search.direct_url,
            },
        }
    finally:
        if browser:
            await browser.close()
        if pw:
            await pw.stop()

    duration = round(time.time() - start, 1)

    if not raw_jobs:
        return {
            "search_name": search.name,
            "duration": duration,
            "raw_count": 0,
            "after_filter": 0,
            "source_breakdown": {"levels_fyi": 0},
            "company_breakdown": {},
            "include_keywords": search.title_include_keywords or [],
            "exclude_keywords": search.title_exclude_keywords or [],
            "company_filter": search.company_filter or [],
            "company_exclude": search.company_exclude or [],
            "jobs": [],
            "config": {"mode": "levels_fyi", "url": search.direct_url},
        }

    raw_count = len(raw_jobs)
    include_kw = search.title_include_keywords or []
    exclude_kw = search.title_exclude_keywords or []
    company_filter = search.company_filter or []

    import json
    from backend.scraper._shared.filters import build_search_exclude_sets
    global_exclude_set, search_exclude_set = build_search_exclude_sets(db, search)
    search_exclude = list(search_exclude_set)
    all_exclude = list(global_exclude_set | search_exclude_set)

    body_raw = get_setting(db, "body_exclusion_phrases")
    body_phrases = []
    if body_raw:
        try:
            body_phrases = json.loads(body_raw)
        except json.JSONDecodeError:
            pass

    company_filters = {}  # company_name_lower -> Company object
    company_names = {j.get("company", "") for j in raw_jobs if j.get("company")}
    for cn in company_names:
        from backend.models.db import find_company_by_name
        co = find_company_by_name(db, cn)
        if co and (co.title_exclude_keywords or (co.title_include_expr and co.title_include_expr.strip())):
            company_filters[cn.lower()] = co

    from collections import Counter
    company_counts = Counter(j["company"] for j in raw_jobs if j.get("company"))
    company_breakdown = dict(company_counts.most_common(20))

    results = []
    for j in raw_jobs:
        title = j["title"]
        title_lower = title.lower()
        kept = True
        reason = None

        if include_kw and not any(include_hit(kw, title_lower) for kw in include_kw):
            kept = False
            reason = f"No match for: {', '.join(include_kw)}"
        if kept and exclude_kw:
            matched = [kw for kw in exclude_kw if re.search(r'\b' + re.escape(kw) + r'\b', title_lower)]
            if matched:
                kept = False
                reason = f"Excluded by: {', '.join(matched)}"
        if kept and company_filter:
            company_lower = (j.get("company") or "").lower()
            if company_lower not in {cf.lower() for cf in company_filter}:
                kept = False
                reason = f"Company filter: {', '.join(company_filter)}"

        if kept and (global_exclude_set or search_exclude):
            company_lower = (j.get("company") or "").lower()
            if company_lower in global_exclude_set:
                kept = False
                reason = f"Company excluded (global): {company_lower}"
            elif company_lower in set(search_exclude):
                kept = False
                reason = f"Company excluded: {company_lower}"

        if kept and body_phrases:
            desc = j.get("description") or ""
            if desc:
                from backend.analyzer.h1b_checker import scan_jd_for_h1b_flags
                body_result = scan_jd_for_h1b_flags(desc, body_phrases)
                if body_result["jd_flag"]:
                    kept = False
                    reason = f"Body exclusion: {body_result['jd_snippet'][:80] if body_result['jd_snippet'] else 'matched'}"

        if kept:
            co_name = (j.get("company") or "").lower()
            co_obj = company_filters.get(co_name)
            if co_obj:
                co_kept, co_rej = _apply_company_filters([j], co_obj)
                if not co_kept:
                    kept = False
                    if co_obj.title_exclude_keywords:
                        matched_kw = [kw for kw in co_obj.title_exclude_keywords if re.search(r'\b' + re.escape(kw.lower()) + r'\b', title_lower)]
                        if matched_kw:
                            reason = f"Company '{co_obj.name}' excludes: {', '.join(matched_kw)}"
                    if not reason and co_obj.title_include_expr:
                        reason = f"Company '{co_obj.name}' include expr: {co_obj.title_include_expr}"
                    if not reason:
                        reason = f"Company '{co_obj.name}' filter"

        salary = None
        if j.get("salary_min"):
            salary = f"${j['salary_min']:,}"
            if j.get("salary_max"):
                salary += f" – ${j['salary_max']:,}"

        display_url = j.get("application_url") or j.get("url", "")
        desc = j.get("description") or ""
        has_desc = bool(desc and len(desc) > 50)

        results.append({
            "title": title,
            "company": j.get("company", ""),
            "url": display_url,
            "levelsfyi_url": j.get("url", ""),
            "source": "levels_fyi",
            "location": j.get("location", ""),
            "salary": salary,
            "has_description": has_desc,
            "desc_length": len(desc) if has_desc else 0,
            "kept": kept,
            "reason": reason,
            "date_posted": j.get("date_posted", ""),
        })

    after_filter = sum(1 for r in results if r["kept"])

    with_apply_url = sum(1 for j in raw_jobs if j.get("application_url"))
    with_desc = sum(1 for j in raw_jobs if j.get("description") and len(j["description"]) > 50)
    with_salary = sum(1 for j in raw_jobs if j.get("salary_min"))

    return {
        "search_name": search.name,
        "duration": duration,
        "raw_count": raw_count,
        "after_filter": after_filter,
        "source_breakdown": {"levels_fyi": raw_count},
        "company_breakdown": company_breakdown,
        "enrichment": {
            "with_apply_url": with_apply_url,
            "with_description": with_desc,
            "with_salary": with_salary,
        },
        "include_keywords": include_kw,
        "exclude_keywords": exclude_kw,
        "company_filter": company_filter,
        "company_exclude": all_exclude,
        "company_filters_applied": list(company_filters.keys()),
        "jobs": results,
        "config": {"mode": "levels_fyi", "url": search.direct_url},
    }


def _last_source_errors(last_log) -> list:
    """Per-board failures from a search's most recent ScrapeLog row."""
    if last_log is None:
        return []
    from backend.scraper.orchestrator import source_errors, source_label
    return [
        {"source": key, "label": source_label(key), "error": err}
        for key, err in source_errors(getattr(last_log, "source_breakdown", None))
    ]


def _query_plan_summary(s: Search) -> Optional[dict]:
    """How many queries one run makes, and what the boards cannot do with them; null for a
    source that is not a keyword search."""
    if (s.search_mode or "keyword") != "keyword":
        return None
    plan = query_plan.expand(s)
    return {"terms": len(plan.terms), "queries": len(plan.queries), "notes": plan.notes}


def _search_to_dict(s: Search, last_log=None, waiting: Optional[dict] = None) -> dict:
    """`waiting` is `cooldown.waiting(None)`, read once for a whole list."""
    from backend.scraper.orchestrator import cooldown_sources
    boards = cooldown_sources(s)
    return {
        "id": str(s.id),
        "name": s.name,
        "active": s.active,
        "sources": s.sources,
        "search_mode": s.search_mode,
        "search_term": s.search_term,
        "direct_url": s.direct_url,
        "location": s.location,
        "country": s.country,
        "is_remote": s.is_remote,
        "job_type": s.job_type,
        "search_terms": s.search_terms,
        "job_types": s.job_types,
        "group_budget": s.group_budget,
        "category": s.category,
        "priority": s.priority,
        "source_options": s.source_options,
        "query_plan": _query_plan_summary(s),
        "hours_old": s.hours_old,
        "results_wanted": s.results_wanted,
        "title_include_keywords": s.title_include_keywords,
        "title_exclude_keywords": s.title_exclude_keywords,
        "company_filter": s.company_filter,
        "company_exclude": s.company_exclude,
        "exclude_active_companies": bool(s.exclude_active_companies),
        "max_pages": s.max_pages,
        "min_fit_score": s.min_fit_score,
        "require_salary": s.require_salary,
        "auto_scoring_depth": s.auto_scoring_depth,
        "selected_resume_ids": s.selected_resume_ids or [],
        "run_interval_minutes": s.run_interval_minutes,
        "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None,
        "warning_acknowledged_at": s.warning_acknowledged_at.isoformat() if s.warning_acknowledged_at else None,
        # True while the acknowledgement still covers the newest run — the UI
        # mutes the warning instead of hiding it, so the history stays readable.
        "warning_acknowledged": is_acknowledged(
            getattr(last_log, "ran_at", None), s.warning_acknowledged_at),
        "created_at": s.created_at.isoformat() if s.created_at else None,
        # most recent ScrapeLog for this search (None until it has run once)
        "last_error": (scrub(last_log.error) if last_log else None),
        "last_run_stopped": bool(last_log and (last_log.query_breakdown or {}).get("stopped")),
        "last_run_warning": (bool(last_log.is_warning) if last_log else False),
        # Boards that hard-failed on the last run, e.g.
        # [{"source": "zip_recruiter", "label": "ZipRecruiter", "error": "403"}]
        "last_source_errors": _last_source_errors(last_log),
        "last_jobs_found": (last_log.jobs_found if last_log else None),
        "last_new_jobs": (last_log.new_jobs if last_log else None),
        # Per term, type and board (null after a one-query run that left nothing out); this account's own terms.
        "last_query_breakdown": (last_log.query_breakdown if last_log and (last_log.query_breakdown or {}).get("totals")
                                 else None),
        # Its boards that are left alone after a refusal: [{source, label, until, reason}]
        "cooldowns": _cooldown_rows(cooldown.waiting(boards) if waiting is None else waiting, boards),
        "last_duration": (last_log.duration_seconds if last_log else None),
    }
