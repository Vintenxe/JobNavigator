"""What produced each stored score, and whether it still holds.

`apply_score_result` is the one place a scoring result is written onto a job. Besides the score
it stores `job.score_meta[key]` (keyed like `cv_scores`): depth, time, model and short hashes of
everything the model was given. `stale_reasons_for` compares those hashes with what a run would
send now and names what changed. Nothing here starts a run: a stale score stays, labelled, until
the user scores again.

    score_meta[key] = {
        "depth"            light | full: what this résumé got (the résumés a Full run did not
                           describe are "light")
        "run_depth"        the depth of the run, which decides the schema that was used
        "report_depth"     "full" when a report is stored for this résumé, else None
        "report_current"   the stored report comes from the run that set the score
        "scored_at", "provider", "model", "run_id", "truncated", "validation", "notes"
        "resume_id", "resume_name", "resume_hash"
        "context_hash", "posting_hash", "rubric_hash", "schema_hash"
    }

A score without an entry was made before this existed: its provenance is unknown, not stale.
The hashes hold no text and cannot be turned back into any.
"""
import hashlib
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Optional

from sqlalchemy.orm.attributes import flag_modified

from backend.analyzer.score_keys import (
    PERSONA, is_resume_key, key_for, label_map, names_for, resume_names,
)
from backend.analyzer.scoring_context import RULES_VERSION
from backend.redact import scrub

SKIPPED = "_skipped"      # the no-text sentinel kept in cv_scores


# ── Hashes ───────────────────────────────────────────────────────────────────

def _hash(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


def resume_hash(text: str) -> str:
    """Of the résumé text a prompt carries, so a rename or a new phone number changes nothing."""
    return _hash(text or "")


def context_hash(candidate: Optional[dict]) -> str:
    """Of every candidate fact scoring may use, whether or not a posting asks for it. Nothing
    filled in and context turned off are the same thing here."""
    return _hash(candidate or {})


def posting_hash(job, text: str) -> str:
    """Of the posting's text and the facts that weigh in a score. Dates and an LCA estimate are
    left out: they are filled in later and say nothing new about the job itself."""
    def g(name):
        return getattr(job, name, None)
    stated = g("salary_source") in ("posting", "levels_fyi")
    return _hash({
        "text": " ".join((text or "").split()),
        "title": g("title"), "company": g("company"), "location": g("location"),
        "arrangement": [bool(g("arr_remote")), bool(g("arr_hybrid")), bool(g("arr_onsite"))],
        "employment": g("employment_type"),
        "pay": [_plain(g("pay_min")), _plain(g("pay_max")), g("pay_currency"), g("pay_period")],
        "salary": [_plain(g("salary_min")), _plain(g("salary_max"))] if stated else None,
    })


def _plain(n):
    """150000 and 150000.0 alike: the driver may return either."""
    return float(n) if isinstance(n, (int, float)) else n


def rubric_hash(rubric: str) -> str:
    """Of the user's rubric and the version of the rules the code adds to it."""
    return _hash(f"{RULES_VERSION}\n{rubric or ''}")


def schema_hash(schema: str) -> str:
    return _hash(schema or "")


# ── Writing a result ─────────────────────────────────────────────────────────

def _numbers(scores) -> dict:
    return {k: v for k, v in (scores or {}).items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def settle_best(job, prefer=()) -> None:
    """Set best_cv and best_cv_score from the stored scores. Among tied résumés the first of
    `prefer`, then the one that was best before, then the first stored wins."""
    numeric = _numbers(job.cv_scores)
    if not numeric:
        job.best_cv, job.best_cv_score = None, None
        return
    top = max(numeric.values())
    tied = [k for k, v in numeric.items() if v == top]
    job.best_cv = next((k for k in (*prefer, job.best_cv) if k in tied), tied[0])
    job.best_cv_score = float(top)


def run_best(result) -> tuple:
    """(label, score) of the best résumé of one run, (None, None) when nothing was scored."""
    numeric = _numbers((result or {}).get("scores"))
    if not numeric:
        return None, None
    top = max(numeric.values())
    named = result.get("best_cv")
    return (named if numeric.get(named) == top else next(k for k, v in numeric.items() if v == top)), top


def meta_entry(result, label, cv_texts, depth, *, has_report: bool, new_report: bool) -> dict:
    """The provenance of one résumé's score in this run."""
    now = datetime.now(timezone.utc).isoformat()
    return {
        "depth": "full" if new_report else "light",
        "run_depth": depth,
        "report_depth": "full" if has_report or new_report else None,
        "report_current": new_report,
        "scored_at": now,
        "resume_id": getattr(cv_texts, "resume_of", {}).get(label),
        "resume_name": label,
        "resume_hash": resume_hash(cv_texts[label]) if label in cv_texts else None,
        **((result.get("_meta") or {}).get(label) or {}),
    }


def apply_score_result(job, result, cv_texts, depth: str) -> bool:
    """Write one run's result onto `job` (locked by the caller, who commits). False, with nothing
    changed, when the result holds no score.

    Scores merge by résumé. A report is filed under the résumé of this run it describes. A résumé
    whose number changed without a new report keeps its old report, marked not current."""
    result, depth = result or {}, "full" if depth == "full" else "light"
    scores = _numbers(result.get("scores"))
    if not scores:
        return False
    best_label, _ = run_best(result)
    new_reports = result.get("_reports") or (
        {best_label: result["_scoring_report"]} if result.get("_scoring_report") else {})
    new_reports = {key_for(label, cv_texts): r for label, r in new_reports.items() if label in scores}

    reports = dict(job.scoring_report or {})
    if "summary" in reports:      # flat: a single résumé's report that names it inside
        owner = reports.pop("scored_with", None) or job.best_cv or "Unknown"
        reports = {owner: reports}
    metas = dict(job.score_meta or {})
    for label in scores:
        key = key_for(label, cv_texts)
        metas[key] = meta_entry(result, label, cv_texts, depth,
                                has_report=key in reports, new_report=key in new_reports)
    if new_reports:
        job.scoring_report = {**reports, **new_reports}
        flag_modified(job, "scoring_report")

    kept = {k: v for k, v in (job.cv_scores or {}).items() if k != SKIPPED}
    job.cv_scores = {**kept, **{key_for(label, cv_texts): v for label, v in scores.items()}}
    job.cv_score_names = {**(job.cv_score_names or {}), **names_for(cv_texts, scores)}
    job.score_meta = metas
    settle_best(job, prefer=(key_for(best_label, cv_texts),))
    # A run that scored some résumés and failed on others says so; otherwise the failure is over.
    note_failure(job, result.get("_partial_error"))
    return True


def note_failure(job, reason: Optional[str]) -> None:
    """Record why the last attempt failed (None: it did not). Scores of earlier runs stay."""
    job.score_error = scrub(reason)[:500] if reason else None
    job.score_error_at = datetime.now(timezone.utc) if reason else None


# ── Is it still true? ────────────────────────────────────────────────────────

def stale_reasons_for(db, jobs) -> dict:
    """{job.id: {stored key: [reasons]}} for every score with provenance; an empty list means it
    still holds. Reasons: resume_changed, resume_deleted, context_changed, posting_changed,
    rubric_changed. Reads the résumés, the Persona, the settings and any cached page text once
    for the whole list."""
    rows = {j.id: (j, {k: e for k, e in j.score_meta.items() if isinstance(e, dict)})
            for j in jobs if isinstance(getattr(j, "score_meta", None), dict) and j.score_meta}
    if not rows:
        return {}
    from backend.accounts.owned import get_persona
    from backend.accounts.settings import get_setting
    from backend.analyzer.cv_scorer import scoring_text
    from backend.analyzer.scoring_context import load_candidate

    context_now = context_hash(load_candidate(db))
    rubric_now = rubric_hash(get_setting(db, "scoring_rubric") or "")
    schema_now = {d: schema_hash(get_setting(db, f"scoring_output_{d}") or "") for d in ("light", "full")}
    resumes_now = _resume_hashes(db, [e for _j, entries in rows.values() for e in entries.values()])
    if any(PERSONA in entries for _j, entries in rows.values()):
        persona = get_persona(db, create=False)
        resumes_now[PERSONA] = resume_hash(scoring_text((persona.resume_content if persona else None) or {}))
    texts = _posting_texts(db, [j for j, _e in rows.values()])

    def reasons(job, key, e):
        out = []
        rid = e.get("resume_id") or (key if key == PERSONA or is_resume_key(key) else None)
        if rid is not None:
            if rid not in resumes_now:
                out.append("resume_deleted")
            elif _differs(e.get("resume_hash"), resumes_now[rid]):
                out.append("resume_changed")
        if _differs(e.get("context_hash"), context_now):
            out.append("context_changed")
        # No text at hand (a cached page that was cleaned up) says nothing about the posting.
        if texts.get(job.id) and _differs(e.get("posting_hash"), posting_hash(job, texts[job.id])):
            out.append("posting_changed")
        if (_differs(e.get("rubric_hash"), rubric_now)
                or _differs(e.get("schema_hash"), schema_now.get(e.get("run_depth")))):
            out.append("rubric_changed")
        return out

    return {jid: {key: reasons(job, key, e) for key, e in entries.items()} for jid, (job, entries) in rows.items()}


def _differs(then, now) -> bool:
    return then is not None and now is not None and then != now


def _resume_hashes(db, entries) -> dict:
    import uuid
    from backend.analyzer.cv_scorer import scoring_text
    from backend.models.db import Resume
    ids = {uuid.UUID(str(e["resume_id"])) for e in entries if is_resume_key(e.get("resume_id"))}
    if not ids:
        return {}
    return {str(rid): resume_hash(scoring_text(data or {}))
            for rid, data in db.query(Resume.id, Resume.json_data).filter(Resume.id.in_(ids)).all()}


def _posting_texts(db, jobs) -> dict:
    """{job.id: the text a run would score now}. A description the caller already loaded is used
    as it is; the rest, and the deferred cached pages, come in one query."""
    from sqlalchemy import inspect
    from backend.analyzer.cv_scorer import stored_job_text
    from backend.models.db import Job
    out, missing = {}, []
    for j in jobs:
        state = inspect(j, raiseerr=False)
        loaded = state is None or "description" not in state.unloaded
        if loaded and len((j.description or "").strip()) > 50:
            out[j.id] = stored_job_text(j)[0]
        else:
            missing.append(j.id)
    if missing:
        for row in db.query(Job.id, Job.description, Job.cached_page_text, Job.url, Job.apply_url).filter(Job.id.in_(missing)):
            out[row.id] = stored_job_text(SimpleNamespace(**row._mapping))[0]
    return out


def score_meta_view(db, job, stale: Optional[dict] = None, names: Optional[dict] = None) -> dict:
    """`score_meta` for the API: {display name: {..., "stale": [reasons], "report_current": bool}},
    the names being the ones score_keys.display() gives the same job's scores. For a list, pass
    `stale` = stale_reasons_for(db, jobs).get(job.id) and `names` = resume_names(db), so nothing
    is read per row."""
    metas = job.score_meta if isinstance(job.score_meta, dict) else {}
    if not metas:
        return {}
    if stale is None:
        stale = stale_reasons_for(db, [job]).get(job.id)
    if names is None:
        names = resume_names(db)
    labels = label_map(job.cv_scores, job.scoring_report, job.best_cv, job.cv_score_names, names)
    return {labels[key]: {**e, "report_current": bool(e.get("report_current")), "stale": list((stale or {}).get(key) or [])}
            for key, e in metas.items() if isinstance(e, dict) and key in labels}
