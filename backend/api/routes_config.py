"""Configuration export and import: the searches and the settings that say how the app works, as
one JSON file to keep or to move to another install.

The file holds only what is named here. A key, password, cookie, token, address of a person or a
local server, chat id or proxy is on no list, so a setting added later stays out until someone
decides otherwise. Prompts can hold what the user wrote about themselves: only on request.

An import starts as a preview. Applying it takes the searches and settings the caller picked and no
other, creates searches paused and next to the ones that are there, and changes a setting only
where the caller could change it on the Settings screen, through the same checks.
"""
import json
import logging
import re
from typing import Any, Optional, get_args

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, StrictBool, ValidationError
from sqlalchemy.orm import Session

from backend.accounts import settings as acct_settings
from backend.api.routes_searches import MAX_DIRECT_URL, SearchCreate, checked_payload
from backend.models.db import Search, get_db, utcnow
from backend.redact import HIDDEN, scrub
from backend.scraper.search_modes import EXTENSION_MODES, get_mode

logger = logging.getLogger("jobnavigator.config")

router = APIRouter(prefix="/config", tags=["config"])

FORMAT, VERSION = "jobnavigator-config", 1
MAX_SEARCHES = 200
MAX_BYTES = 2 * 1024 * 1024
MAX_NAME, MAX_TEXT, MAX_LIST = 200, 2000, 2000
MAX_NUMBER = 10_000_000

# What a search is made of: the fields its form sends. `active` is in the file to read; an
# imported search is always paused. Its résumés are ids of this account, so they stay out.
SEARCH_FIELDS = tuple(k for k in SearchCreate.model_fields if k != "selected_resume_ids")
NULLABLE_FIELDS = {k for k, f in SearchCreate.model_fields.items()
                   if f.annotation is Any or type(None) in get_args(f.annotation)}

SETTING_KEYS = (
    # filters
    "title_exclude_global", "company_exclude_global", "body_exclusion_phrases", "job_countries_allowed",
    "dedup_copy_link", "dedup_copy_city", "dedup_copy_repost", "dedup_distinct_requisitions", "dedup_tracking_params",
    # scoring and writing
    "scoring_default_depth", "scoring_full_scope", "scoring_candidate_context", "scoring_job_text_chars",
    "scoring_max_jobs_per_pass",
    "on_save_action", "tailor_auto_quick_score", "fit_score_threshold", "prompt_caching_enabled",
    "resume_template", "cover_letter_template", "cover_letter_default_voice", "autofill_default_length", "prep_include",
    "email_llm_enabled", "email_llm_confidence_threshold",
    # schedule and limits
    "scrape_interval_minutes", "email_check_interval_minutes", "job_archive_after_days", "auto_reject_after_days",
    "digest_cron", "reject_cron", "cleanup_cron", "h1b_cron", "backup_cron",
    "scrape_max_concurrent", "scoring_max_concurrent", "tailoring_max_concurrent",
)
PROMPT_KEYS = (
    "scoring_rubric", "scoring_output_light", "scoring_output_full", "cv_tailor_prompt", "persona_tailor_prompt",
    "cover_letter_prompt", "cover_letter_voice_presets", "autofill_prompt", "prep_ask", "email_llm_prompt",
)
MANAGED = "Managed by the account owner"


def _parsed(stored):
    """A stored setting as GET /settings serves it."""
    try:
        return json.loads(stored)
    except (TypeError, ValueError):
        return stored


def _stored(value) -> str:
    """A value as PATCH /settings stores it."""
    return json.dumps(value) if isinstance(value, (list, dict, bool)) else str(value)


# ── Export ───────────────────────────────────────────────────────────────────

def _search_row(search: Search) -> dict:
    row = {k: getattr(search, k) for k in SEARCH_FIELDS}
    row["direct_url"] = scrub(row["direct_url"])
    return row


def export_document(db, include_prompts: bool = False) -> dict:
    searches = [_search_row(s) for s in db.query(Search).order_by(
        Search.priority.asc().nullslast(), Search.created_at, Search.id) if s.search_mode not in EXTENSION_MODES]
    settings = []
    for key in SETTING_KEYS + (PROMPT_KEYS if include_prompts else ()):
        value = acct_settings.get_setting(db, key)
        if value is not None:
            settings.append({"key": key, "value": _parsed(value)})
    return {"format": FORMAT, "version": VERSION, "exported_at": utcnow().isoformat(),
            "searches": searches, "settings": settings}


@router.get("/export")
def export_config(include_prompts: bool = False, db: Session = Depends(get_db)):
    """This account's searches and its non-personal settings: `{format, version, exported_at,
    searches: [the fields of POST /searches], settings: [{key, value}]}`. Never a key, password,
    session, e-mail address, chat id, proxy or server address. The prompts, which can hold personal
    text, only with `include_prompts=true`. The built-in browser-extension searches are left out."""
    content = json.dumps(export_document(db, include_prompts), ensure_ascii=False, indent=1)
    name = f"jobnavigator-config-{utcnow():%Y-%m-%d}.json"
    return Response(content=content.encode("utf-8", "replace"), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ── Import ───────────────────────────────────────────────────────────────────

class ConfigImport(BaseModel):
    document: Any
    dry_run: StrictBool = True
    # {"searches": [index in the file], "settings": [key]}: what to take when dry_run is false
    apply: Optional[dict] = None


def _read(document) -> tuple[list, list]:
    """(searches, settings) of the file, or a 400 that says why it is not one."""
    def bad(text):
        raise HTTPException(status_code=400, detail=text)

    if not isinstance(document, dict) or document.get("format") != FORMAT:
        bad("This is not a JobNavigator configuration file")
    version = document.get("version")
    if version != VERSION or isinstance(version, bool):
        bad(f"This file has version {str(version)[:20]}; this release reads version {VERSION}")
    searches, settings = document.get("searches") or [], document.get("settings") or []
    if not isinstance(searches, list) or not isinstance(settings, list):
        bad("The file cannot be read: searches and settings must be lists")
    if len(searches) > MAX_SEARCHES:
        bad(f"The file holds {len(searches)} searches, {MAX_SEARCHES} at most")
    if len(settings) > 500:
        bad("The file holds too many settings")
    try:
        size = len(json.dumps(document, ensure_ascii=False).encode("utf-8", "surrogatepass"))
    except (ValueError, RecursionError):
        bad("The file cannot be read")
    if size > MAX_BYTES:
        bad(f"The file is too large ({MAX_BYTES // 1024 // 1024} MB at most)")
    return searches, settings


def _text_problem(value, limit: int) -> Optional[str]:
    if len(value) > limit:
        return f"longer than {limit} characters"
    if "\x00" in value or any("\ud800" <= c <= "\udfff" for c in value):
        return "characters that cannot be stored"
    return None


def _field_problem(field: str, value) -> Optional[str]:
    """What the form keeps out by its controls and the API does not check."""
    if isinstance(value, str):
        problem = _text_problem(value, {"name": MAX_NAME, "direct_url": MAX_DIRECT_URL}.get(field, MAX_TEXT))
        return f"{field}: {problem}" if problem else None
    if isinstance(value, int) and not isinstance(value, bool) and not 0 <= value <= MAX_NUMBER:
        return f"{field}: must be from 0 to {MAX_NUMBER}"
    if isinstance(value, list) and field != "search_terms":
        if len(value) > MAX_LIST or any(not isinstance(v, str) for v in value):
            return f"{field}: must be a list of at most {MAX_LIST} texts"
        return next((f"{field}: {p}" for p in (_text_problem(v, MAX_TEXT) for v in value) if p), None)
    return None


def _plan_search(row, errors: list, warnings: list) -> Optional[dict]:
    """The columns of a new search for one row of the file, or None with the reason in `errors`."""
    if not isinstance(row, dict):
        errors.append("This entry is not a search")
        return None
    unknown = sorted(str(k)[:40] for k in row if k not in SEARCH_FIELDS)
    if unknown:
        warnings.append("Left out, this release does not know them: " + ", ".join(unknown[:10]))
    # A null in a field that takes none (a row from an old release) means its default.
    fields = {k: row[k] for k in SEARCH_FIELDS if k in row and (row[k] is not None or k in NULLABLE_FIELDS)}
    fields["active"] = False
    if not isinstance(fields.get("name"), str) or not fields["name"].strip():
        errors.append("The search has no name")
        return None
    fields["name"] = re.sub(r"[\x00-\x1f\x7f]", " ", fields["name"]).strip()
    errors.extend(p for p in (_field_problem(k, v) for k, v in fields.items()) if p)
    if fields.get("auto_scoring_depth", "off") not in ("off", "light", "full"):
        errors.append("auto_scoring_depth: must be off, light or full")
    mode = get_mode(fields.get("search_mode") or "keyword") if isinstance(fields.get("search_mode"), (str, type(None))) else None
    if mode is None or mode.extension:
        errors.append(f"This release cannot create a search of the type “{str(fields.get('search_mode'))[:40]}”")
    if errors:
        return None
    if HIDDEN in (fields.get("direct_url") or ""):
        warnings.append("Its address had a key in it, which the file does not carry. Add it before you run the search.")
    try:
        return checked_payload(SearchCreate(**fields))
    except ValidationError as e:
        errors.extend(f"{'.'.join(str(p) for p in x['loc'])}: {x['msg']}" for x in e.errors()[:5])
    except HTTPException as e:
        errors.append(str(e.detail))
    return None


def _plain(value):
    return None if value in ("", [], {}) else value


def _preview_searches(db, rows: list) -> tuple[list, list]:
    """([preview entry], [payload or None]) for the file's searches."""
    mine: dict = {}
    for s in db.query(Search).order_by(Search.created_at):
        mine.setdefault(s.name, s)
    taken = set(mine)
    entries, plans = [], []
    for n, row in enumerate(rows):
        errors, warnings = [], []
        payload = _plan_search(row, errors, warnings)
        name = payload["name"] if payload else str((row.get("name") if isinstance(row, dict) else "") or f"Search {n + 1}")[:MAX_NAME]
        entry = {"index": n, "name": name, "status": "invalid", "new_name": None, "changes": [], "values": {},
                 "warnings": warnings, "errors": errors}
        if payload:
            there = mine.get(name)
            if there is None:
                entry["status"] = "added"
            else:
                old = _search_row(there)
                entry["changes"] = [{"field": k, "old": old[k], "new": payload[k]} for k in SEARCH_FIELDS
                                    if k != "active" and _plain(old[k]) != _plain(payload[k])]
                entry["status"] = "changed" if entry["changes"] else "same"
            entry["values"] = {k: v for k, v in payload.items() if k not in ("name", "active") and _plain(v) is not None}
            if entry["status"] != "same":
                new, count = name, 2
                while new in taken:
                    new = f"{name} (imported)" if count == 2 else f"{name} (imported {count - 1})"
                    count += 1
                taken.add(new)
                payload["name"] = entry["new_name"] = new
        entries.append(entry)
        plans.append(payload)
    return entries, plans


def _setting_problem(key: str, value) -> Optional[str]:
    """Why `value` cannot be stored for `key`, or None: its shape here, the rest by the checks of
    PATCH /settings."""
    from backend.api.routes_settings import _check_template_setting
    from backend.seed import DEFAULT_SETTINGS, invalid_setting_values
    default = _parsed(DEFAULT_SETTINGS[key][0])
    if isinstance(default, list):
        kind = dict if key == "cover_letter_voice_presets" else str
        if not isinstance(value, list) or len(value) > MAX_LIST or any(not isinstance(v, kind) for v in value):
            return "must be a list of " + ("voices" if kind is dict else "texts")
        texts = [t for v in value for t in (v.values() if kind is dict else (v,))]
        if any(not isinstance(t, str) for t in texts):
            return "must be a list of voices with texts only"
        if key == "job_countries_allowed" and any(not re.fullmatch(r"[A-Z]{2}", t) for t in texts):
            return "must be a list of two-letter country codes"
    elif isinstance(value, (list, dict)) or value is None:
        return "must be a single value"
    else:
        texts = [str(value)]
    limit = 50_000 if key in PROMPT_KEYS else MAX_TEXT
    problem = next((p for p in (_text_problem(t, limit) for t in texts) if p), None)
    if problem:
        return problem
    invalid = invalid_setting_values({key: value})
    if invalid:
        return invalid[0].partition(": ")[2] or invalid[0]
    if key in ("cover_letter_template", "resume_template"):
        try:
            _check_template_setting(key, value)
        except HTTPException:
            return "this install has no such template"
    return None


def _writable(db, key: str) -> bool:
    try:
        acct_settings.write_targets(db, [key])
        return True
    except acct_settings.SettingNotWritable:
        return False


def _preview_settings(db, rows: list) -> list:
    entries, seen = [], set()
    for row in rows:
        key = row.get("key") if isinstance(row, dict) else None
        entry = {"key": str(key)[:80], "status": "invalid", "old": None, "new": None, "editable": False, "error": None}
        if not isinstance(key, str) or key not in SETTING_KEYS + PROMPT_KEYS:
            # Not repeated back: whatever it holds is not a setting this file may carry.
            entry["error"] = "This setting cannot be imported"
        elif key in seen:
            entry["error"] = "The file has this setting twice"
        else:
            seen.add(key)
            value = row.get("value")
            entry.update(old=_parsed(acct_settings.get_setting(db, key)), new=value, editable=_writable(db, key),
                         error=_setting_problem(key, value))
            if entry["error"] is None:
                entry["status"] = "same" if _parsed(_stored(value)) == entry["old"] else "changed"
                if not entry["editable"]:
                    entry["error"] = MANAGED
        entries.append(entry)
    return entries


def _picked(apply, searches: list, settings: list) -> tuple[list, list]:
    """The preview entries the caller picked, or the 4xx that stops the whole import."""
    apply = apply or {}
    wanted, keys = apply.get("searches") or [], apply.get("settings") or []
    if not isinstance(wanted, list) or not isinstance(keys, list):
        raise HTTPException(status_code=422, detail="apply takes lists: searches (indexes) and settings (keys)")
    if not wanted and not keys:
        raise HTTPException(status_code=422, detail="Nothing is selected to import")
    by_key = {e["key"]: e for e in reversed(settings)}
    chosen = []
    for n in dict.fromkeys(wanted):
        if not isinstance(n, int) or isinstance(n, bool) or not 0 <= n < len(searches):
            raise HTTPException(status_code=422, detail="apply.searches names a search that is not in the file")
        if searches[n]["status"] == "invalid":
            raise HTTPException(status_code=422, detail=f"“{searches[n]['name']}” cannot be imported: {searches[n]['errors'][0]}")
        chosen.append(searches[n])
    picked = []
    for key in dict.fromkeys(str(k) for k in keys):
        entry = by_key.get(key)
        if entry is None:
            raise HTTPException(status_code=422, detail="apply.settings names a setting that is not in the file")
        if entry["status"] == "invalid":
            raise HTTPException(status_code=422, detail=f"{key} cannot be imported: {entry['error']}")
        if not entry["editable"]:
            raise HTTPException(status_code=403, detail=f"These settings are managed by the account owner: {key}")
        picked.append(entry)
    return chosen, picked


@router.post("/import")
def import_config(body: ConfigImport, db: Session = Depends(get_db)):
    """Read a configuration file. With `dry_run` (the default) nothing changes and the answer is the
    preview: `searches: [{index, name, status: added|changed|same|invalid, new_name, changes: [{field,
    old, new}], values, warnings, errors}]`, `settings: [{key, status: changed|same|invalid, old, new,
    editable, error}]`.

    With `dry_run: false`, `apply` names what to take. A picked search is created paused; one that has
    the name of an existing search becomes "<name> (imported)" and the existing one stays as it is. One
    entry that cannot be taken stops the import, and nothing is changed. Entries that are the same
    already are left alone. The answer adds `created: [{id, name}]`, `updated: [key]` and `warnings`."""
    searches, settings = _read(body.document)
    entries, plans = _preview_searches(db, searches)
    options = _preview_settings(db, settings)
    out = {"dry_run": body.dry_run, "searches": entries, "settings": options, "created": [], "updated": [], "warnings": []}
    if body.dry_run:
        return out
    chosen, picked = _picked(body.apply, entries, options)
    try:
        made = []
        for entry in chosen:
            if entry["status"] == "same":
                continue
            payload = plans[entry["index"]]
            search = Search(**{**payload, "active": False})
            db.add(search)
            db.flush()
            # An empty number means "no limit" here; the insert put the column's default there.
            for key, value in payload.items():
                if value is None and getattr(search, key) is not None:
                    setattr(search, key, None)
            made.append(search)
        updates = {e["key"]: e["new"] for e in picked if e["status"] == "changed"}
        if updates:
            from backend.api.routes_settings import update_settings
            answer = update_settings(updates, db)   # checks, permissions, side effects; commits the searches too
            out["updated"], out["warnings"] = answer["updated"], answer["warnings"]
        else:
            db.commit()
    except Exception:
        db.rollback()
        raise
    out["created"] = [{"id": str(s.id), "name": s.name} for s in made]
    logger.info("Configuration import: %d searches created, %d settings changed", len(made), len(out["updated"]))
    return out
