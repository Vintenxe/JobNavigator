"""LLM-based CV scorer — scores job vs all uploaded CV versions dynamically."""
from backend.analyzer import score_claims, score_validate, scoring_context
from backend.analyzer.prompt_fence import fence
import asyncio
import json
import logging
import time
from backend.analyzer.llm_client import call_llm, llm_feature
from backend.analyzer.llm_logger import log_llm_call
from backend.analyzer.model_json import UNPARSEABLE_MESSAGE, parse_model_json
from backend.models.db import SessionLocal, Job
from backend.redact import scrub
from backend.accounts.settings import get_setting
from backend.scraper._shared.link_kinds import job_link
from backend.scraper._shared.levels_jobs import is_levels_job

logger = logging.getLogger("jobnavigator.cv_scorer")

# ── Global scoring gate (limits concurrent LLM scoring jobs) ──────────────
# The gate itself lives in job_monitor so launch_background can take it before
# the worker opens its first DB session; this is the same object, re-entrant
# per task, so a worker already inside the gate is not blocked by its own
# score_job_sync call.


def _get_scoring_semaphore():
    """The process-wide scoring gate (`scoring_max_concurrent`)."""
    from backend.job_monitor import get_limiter
    return get_limiter("scoring")


def reset_scoring_semaphore():
    """Drop the gate so the next call re-reads the limit. Called on settings change."""
    from backend.job_monitor import reset_limiter
    reset_limiter("scoring")


def _flatten_resume(json_data: dict, contact: bool = True) -> str:
    """Render a Resume.json_data dict (or Persona.resume_content) to plaintext with '## Section' headers for LLM scoring; empty and hidden sections are omitted, and the header with `contact=False`."""
    from backend.resume_document import flatten
    return flatten(json_data, contact=contact)


from backend.analyzer.score_keys import PERSONA, TAILORED, ScoringSet  # noqa: E402
from backend.analyzer.score_meta import (  # noqa: E402
    SKIPPED, apply_score_result, context_hash, note_failure, rubric_hash, run_best, schema_hash,
)

# Reserved id used in selected_resume_ids / default_resume_id to mean
# "score against Persona.resume_content as a virtual Resume named 'Persona'".
_PERSONA_KEY = "persona"
_PERSONA_DISPLAY = "Persona"


def scoring_text(json_data: dict) -> str:
    """The résumé as scoring sees it: _flatten_resume without the header. Who the candidate is and
    how to reach them (name, mail, phone, address, profile links) is not evidence of fit, so it is
    not sent. Letters and interview prep still use the full text."""
    if not isinstance(json_data, dict):
        return ""
    return _flatten_resume({k: v for k, v in json_data.items() if k != "header"})


def _get_persona_text(db) -> dict:
    """Return {'Persona': flattened_text} when the current account's persona has non-empty resume_content, else {} — only resume_content is used for scoring."""
    from backend.accounts.owned import get_persona
    p = get_persona(db, create=False)
    if not p:
        return {}
    text = scoring_text(p.resume_content or {})
    if not text:
        return {}
    out = ScoringSet()
    out.add(_PERSONA_DISPLAY, text, PERSONA)
    return out


def _get_resume_texts(db) -> dict:
    """Return {Resume.name: flattened_text} for every base Resume + Persona (if populated, always last), ordered by Resume.id for stable cache keys."""
    from backend.models.db import Resume
    out = ScoringSet()
    for r in db.query(Resume).filter(Resume.is_base == True).order_by(Resume.id).all():
        text = scoring_text(r.json_data or {})
        if text:
            out.add(r.name, text, str(r.id))
    out.update(_get_persona_text(db))
    return out


def _get_default_resume(db) -> dict:
    """Return {Resume.name: flat_text} for the default Resume (special id 'persona' returns persona text); empty dict if not set or not found."""
    from backend.models.db import Resume
    # Résumé query is account-scoped: an id from another account finds nothing.
    default_id = (get_setting(db, "default_resume_id") or "").strip()
    if not default_id:
        return {}
    if default_id == _PERSONA_KEY:
        return _get_persona_text(db)
    # R3-05: a stored value that is not a UUID counts as unset (Postgres would raise a
    # DataError in the scoring sweep otherwise).
    import uuid as _uuid
    try:
        rid = _uuid.UUID(default_id)
    except ValueError:
        logger.warning("default_resume_id %r is not a résumé id; ignored", default_id)
        return {}
    r = db.query(Resume).filter(Resume.id == rid, Resume.is_base == True).first()
    if not r:
        return {}
    text = scoring_text(r.json_data or {})
    if not text:
        return {}
    out = ScoringSet()
    out.add(r.name, text, str(r.id))
    return out


def _selection_texts(db, selected) -> dict:
    """The résumés of a company's or a search's selected_resume_ids (Resume UUIDs, 'persona' or
    both). Empty when nothing is selected or nothing of it is left: a deleted résumé is ignored."""
    from backend.models.db import Resume
    out = ScoringSet()
    resume_ids = [s for s in selected or [] if s != _PERSONA_KEY]
    if resume_ids:
        for r in db.query(Resume).filter(Resume.is_base == True, Resume.id.in_(resume_ids)).order_by(Resume.id).all():
            text = scoring_text(r.json_data or {})
            if text:
                out.add(r.name, text, str(r.id))
    if _PERSONA_KEY in (selected or []):
        out.update(_get_persona_text(db))
    return out


# How a search scores what it finds, deepest first.
_DEPTH_RANK = {"full": 2, "light": 1}


def _rank(search) -> int:
    return _DEPTH_RANK.get(search.auto_scoring_depth, 0)


def finders_of(db, jobs) -> dict:
    """{job.id: [Search]}: the searches that found each job, deepest automatic scoring first, then
    the one on the job itself, then by when they first saw it. A search whose own filters dropped
    the job did not find it, nor did one that is not known to have kept it. Two queries for the whole list."""
    from backend.models.db import JobSighting, Search
    ids = {j.id: [j.search_id] if j.search_id else [] for j in jobs}
    if not ids:
        return {}
    seen = (db.query(JobSighting.job_id, JobSighting.search_id)
            .filter(JobSighting.job_id.in_(list(ids)), JobSighting.search_id.isnot(None), JobSighting.kept.is_(True))
            .order_by(JobSighting.first_seen_at, JobSighting.id))
    for job_id, search_id in seen:
        if search_id not in ids[job_id]:
            ids[job_id].append(search_id)
    wanted = {s for found in ids.values() for s in found}
    rows = {s.id: s for s in db.query(Search).filter(Search.id.in_(list(wanted))).all()} if wanted else {}
    return {job_id: sorted((rows[s] for s in found if s in rows), key=_rank, reverse=True)
            for job_id, found in ids.items()}


def _texts_for_job(db, company, finders, default=None, seen: dict | None = None) -> dict:
    """The résumés a job is scored against when nobody names them: the company's selection, else
    that of the search that found it, else `default` (worked out when None). A selection
    the app filled in for the company (`resumes_chosen` False; on an older row, exactly the default
    résumé) is nobody's choice, so there the search's goes first. Of several searches
    the one that scores deepest decides; among equals the first with a selection. `seen` keeps the
    selections already read, for a caller with many jobs."""
    seen = {} if seen is None else seen
    deepest = [s for s in finders if _rank(s) == _rank(finders[0])]
    own = [company] if company is not None else []
    if own and any(s.selected_resume_ids for s in deepest):
        from backend.accounts.settings import default_resume_ids
        if company.resumes_chosen is False or (
                company.resumes_chosen is None and list(company.selected_resume_ids or []) == default_resume_ids(db)):
            own = []
    for owner in own + deepest:
        selected = tuple(getattr(owner, "selected_resume_ids", None) or ())
        if selected and selected not in seen:
            seen[selected] = _selection_texts(db, selected)
        if selected and seen[selected]:
            return seen[selected]
    return default or _get_default_resume(db) or _get_resume_texts(db)


def _get_resume_texts_for_company(db, company) -> dict:
    """The company's selected résumés, else the default, else every base résumé."""
    return _texts_for_job(db, company, [])


def _default_texts_for(db, job) -> dict:
    """The résumés one job is scored against when the caller names none."""
    return _texts_for_job(db, _find_company_for_job(db, job), finders_of(db, [job]).get(job.id, []))


def _cv_texts_for_ids(db, cv_ids: list) -> dict:
    """Return {display label: flattened_text} for explicit cv ids.

    cv_ids may reference base Resumes, tailored Resumes, or the reserved
    'persona' id; no is_base filter — explicit IDs are the caller's responsibility.
    """
    from backend.models.db import Resume
    cv_texts = ScoringSet()
    resume_ids = [c for c in cv_ids if c != _PERSONA_KEY]
    if resume_ids:
        resumes = db.query(Resume).filter(Resume.id.in_(resume_ids)).order_by(Resume.id).all()
        # A single tailored resume is labeled "Tailored" so the frontend's tailored-link
        # handler picks it up; multiple in one batch fall back to Resume.name to avoid a dict-key collision.
        tailored_count = sum(1 for r in resumes if not r.is_base)
        for r in resumes:
            text = scoring_text(r.json_data or {})
            if not text:
                continue
            if not r.is_base and tailored_count == 1:
                cv_texts.add(TAILORED, text, TAILORED, resume_id=str(r.id))
            else:
                # A base, or one of several tailored copies: stored by its id, shown by its name.
                cv_texts.add(r.name, text, str(r.id))
    if _PERSONA_KEY in cv_ids:
        cv_texts.update(_get_persona_text(db))
    return cv_texts


def resolve_score_resume_names(db, job=None, cv_ids: list | None = None) -> list[str]:
    """The names a scoring run will write into job.cv_scores, in scoring order.

    Mirrors score_single_job's résumé selection so a launcher can name the
    résumés of an in-flight run before any score exists.
    """
    if cv_ids:
        return list(_cv_texts_for_ids(db, cv_ids))
    return list(_default_texts_for(db, job) if job is not None else _texts_for_job(db, None, []))


def stored_job_text(job) -> tuple:
    """(text, from the cached page?) of a job as stored; (None, False) when it has none."""
    description = getattr(job, "description", None)
    if description and len(description.strip()) > 50:
        return description.strip(), False

    cached = getattr(job, "cached_page_text", None)
    # a levels.fyi job page caches as a cookie banner: its text is in the page data (_levels_text)
    if cached and len(cached.strip()) > 50 and not is_levels_job(job_link(job) or ""):
        return cached.strip(), True

    return None, False


def _job_text_from_row(job) -> str | None:
    """Job text already on the row (description, then cached page). No I/O, so
    the caller's session is never held across a network call."""
    text, cached = stored_job_text(job)
    if cached:
        logger.info(f"Job {job.id}: using cached_page_text (no description)")
    return text


async def _levels_text(job_id, url: str) -> str | None:
    """A levels.fyi job's description from its page data, saved on the job. A job whose data names
    no employer link is applied to on levels.fyi, so it becomes Easy Apply (levels_jobs). Opens one
    short session after the fetch, like _fetch_job_text."""
    from backend.scraper._shared.levels_jobs import fetch_job
    from backend.scraper._shared.link_kinds import BOARD, mark_easy_apply
    data = await fetch_job(url)
    if not data:
        logger.info(f"Job {job_id}: no job data on its levels.fyi page")
        return None
    desc = data.get("description")
    db = SessionLocal()
    try:
        row = db.query(Job).filter(Job.id == job_id).first()
        if row is not None:
            if desc and not (row.description or "").strip():
                row.description = desc
            if not data.get("application_url") and not row.apply_url and row.link_kind in (BOARD, None):
                mark_easy_apply(row)
            db.commit()
    except Exception as e:
        db.rollback()
        logger.warning(f"Job {job_id}: could not save the levels.fyi description: {e}")
    finally:
        db.close()
    return desc


async def _fetch_job_text(job_id, url: str) -> str | None:
    """Cache the live page for a job that has no text, then read the result back.

    Deliberately takes ids, not an ORM instance: it must be callable with no
    session open, since `_cache_job_page` does an HTTP fetch and possibly a
    Playwright render. Opens one short session at the end to read the result.
    """
    if not url:
        return None
    if is_levels_job(url):
        return await _levels_text(job_id, url)
    logger.info(f"Job {job_id}: no text available, fetching live page")
    try:
        from backend.api.routes_applications import _cache_job_page
        await _cache_job_page(str(job_id), url)
    except Exception as e:
        logger.warning(f"Job {job_id}: live page fetch failed: {e}")
        return None

    db = SessionLocal()
    try:
        text = db.query(Job.cached_page_text).filter(Job.id == job_id).scalar()
    except Exception as e:
        logger.warning(f"Job {job_id}: could not read back cached page: {e}")
        return None
    finally:
        db.close()
    if text and len(text.strip()) > 50:
        return text.strip()
    return None


async def fetch_text_for(job_ref, url: str) -> tuple:
    """(job_ref, text) for a detached job without text, fetched live. The fetch may store facts read
    out of the text (its pay), so the copy is made anew from the row: the prompt then names them,
    and the score's posting hash is of the job as it was scored."""
    text = await _fetch_job_text(job_ref.id, url)
    if not text:
        return job_ref, None
    db = SessionLocal()
    try:
        row = db.query(Job).filter(Job.id == job_ref.id).first()
        if row is not None:
            job_ref = scoring_context.detach_job(row, job_ref.candidate)
    except Exception as e:      # the text is there: score with the facts known before
        logger.warning(f"Job {job_ref.id}: could not read the job again after its fetch: {e}")
    finally:
        db.close()
    return job_ref, text


async def _get_job_text(job: Job, db=None) -> str | None:
    """Job text from description, cached page, or a live fetch; None if nothing is available.

    Passing `db` still means "a live fetch is welcome" (unchanged), but the
    session is NOT held across it: the live path goes through `_fetch_job_text`,
    which owns its own short sessions.
    """
    text = _job_text_from_row(job)
    if text:
        return text
    if db is None:
        return None
    text = await _fetch_job_text(job.id, job_link(job))
    if text and db is not None:
        try:
            db.refresh(job)
        except Exception:
            pass
    return text


# The answer only; the client adds room for reasoning where a model needs it. Full has a status and
# evidence for each requirement (scoring_context.report_addendum), which 2000 could cut off.
MAX_TOKENS = {"light": 600, "full": 4000}

REPORT_KEYS = ("summary", "breakdown", "requirement_mapping", "keyword_coverage_pct",
               "matched_keywords", "missing_keywords", "hard_blockers", "to_verify",
               "preference_notes", "ats_tip")

CUT_OFF_MESSAGE = "The model's reply was cut off at its output limit"


class ScoringFailed(Exception):
    """No usable result; the text is what the user reads."""


async def score_job_sync(job: Job, cv_texts: dict, db=None, depth="light", preloaded_text: str = None) -> dict:
    """Score a job against all provided CV versions under the global scoring semaphore; depth='full' includes a detailed report."""
    sem = _get_scoring_semaphore()
    async with sem:
        return await _score_job_inner(job, cv_texts, db, depth, preloaded_text)


def _scoring_config(db, depth: str):
    """Everything one run reads from the settings, so no session is held while a model answers."""
    from types import SimpleNamespace
    from backend.analyzer.llm_client import resolve_llm_config
    full_schema = get_setting(db, "scoring_output_full") or ""
    llm = resolve_llm_config("scoring", db=db)
    return SimpleNamespace(
        depth=depth,
        rubric=get_setting(db, "scoring_rubric") or "",
        schema=full_schema if depth == "full" else get_setting(db, "scoring_output_light") or "",
        # The five 0-20 categories are checked only while the configured schema asks for them.
        standard=score_validate.is_standard(full_schema),
        each=(get_setting(db, "scoring_full_scope", "best") or "").strip().lower() == "each",
        text_budget=scoring_context.job_text_budget(db),
        # Scoring can override the Primary model (empty = use Primary); the Fallback
        # is applied inside call_llm regardless, which reports the pair that answered.
        provider=llm["provider"], model=llm["model"], api_key=llm["api_key"], effort=llm["effort"],
        caching=get_setting(db, "prompt_caching_enabled", "true").strip().lower() == "true",
    )


def _prompt_parts(job, cv_texts: dict, job_text: str, cfg) -> tuple:
    """(cacheable prefix, per-job suffix, what select_job_text left out)."""
    labels = list(cv_texts)
    cv_sections = [f"Resume Version {i} — {name}:\n{fence(text, 'RESUME', note=False)}"
                   for i, (name, text) in enumerate(cv_texts.items(), 1)]

    schema = cfg.schema
    if schema:
        score_fields = ", ".join(f"{json.dumps(name, ensure_ascii=False)}: 0-100" for name in labels)
        # The shipped schemas write "{CV_NAMES_HERE: 0-100}"; the range is already in each field.
        schema = schema.replace("CV_NAMES_HERE: 0-100", score_fields).replace("CV_NAMES_HERE", score_fields)
        schema = schema.replace('"CV_NAME"', " | ".join(json.dumps(name, ensure_ascii=False) for name in labels))
    if cfg.depth == "full" and cfg.standard:
        schema += "\n\n" + scoring_context.SUM_RULE
    addendum = scoring_context.report_addendum(cfg.schema) if cfg.depth == "full" else ""
    if addendum:
        schema += "\n\n" + addendum

    # CACHEABLE PREFIX: rubric + rules + CV sections + schema. Invariant across jobs scored
    # against the same CV set. Anthropic ephemeral cache TTL = 5 min.
    prefix = "\n\n".join((cfg.rubric, scoring_context.RULES, "\n".join(cv_sections), schema))

    # PER-JOB SUFFIX: the job's facts, what the user confirmed that this posting may need, the JD.
    sent, cut = scoring_context.select_job_text(job_text, cfg.text_budget)
    suffix = [scoring_context.render_job_metadata(job)]
    candidate = getattr(job, "candidate", None)
    if isinstance(candidate, dict):      # None: the setting turned it off
        suffix.append(scoring_context.render_candidate_context(
            scoring_context.build_candidate_context(candidate, job_text, job)))
    if cut["truncated"]:
        suffix.append(f"The posting has {cut['chars']} characters; about {cut['sent_chars']} are below, and markers show "
                      "where text was left out. A requirement you cannot see is unverified, not absent.")
    suffix.append("JOB DESCRIPTION:\n" + fence(sent, "JOB POSTING"))
    return prefix, "\n\n".join(p for p in suffix if p), cut


def _read_reply(resp, labels, cfg) -> dict:
    """The checked reply; raises score_validate.ReplyInvalid with what is wrong with it."""
    try:
        parsed = parse_model_json(resp["text"])
    except json.JSONDecodeError:
        if resp.get("truncated"):
            raise score_validate.ReplyInvalid(["it was cut off at the output limit; answer more briefly"], CUT_OFF_MESSAGE)
        raise score_validate.ReplyInvalid(["it was not a valid JSON object"], UNPARSEABLE_MESSAGE)
    return score_validate.check(parsed, labels, cfg.depth, cfg.standard, cfg.schema)


async def _assess(job, cv_texts: dict, job_text: str, cfg) -> dict:
    """One assessment of `cv_texts`: a model call and, when its reply cannot be used, one more that
    names what was wrong. Provider errors are call_llm's to retry, not ours. Every call is logged
    with its own cost. Returns the checked reply with `_meta`; raises ScoringFailed."""
    system_msg = ("You are a senior tech recruiter evaluating candidate-job fit. Score precisely using the rubric "
                  "provided. Return ONLY valid JSON, no markdown." + scoring_context.SYSTEM_NOTE)
    prefix, prompt, cut = _prompt_parts(job, cv_texts, job_text, cfg)
    raised = scoring_context.authorization_raised(job_text, job)
    max_tokens = MAX_TOKENS[cfg.depth]
    correction = ""

    for attempt in (1, 2):
        started = time.monotonic()
        usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0}
        provider, model, resp = cfg.provider, cfg.model, {}
        error, reply = "cancelled", None      # what is logged if the call never returns
        try:
            # Honor the prompt_caching_enabled setting: with caching off the rubric, résumés and
            # schema go in front of the job text in the prompt itself, so no cache_control block is
            # sent. (They used to be dropped with the prefix, which left the model only the JD.)
            with llm_feature("scoring"):
                resp = await call_llm(
                    prompt + correction if cfg.caching else f"{prefix}\n\n{prompt}{correction}", system_msg, max_tokens,
                    cached_prefix=prefix if cfg.caching else None,
                    provider=cfg.provider, model=cfg.model, api_key=cfg.api_key, effort=cfg.effort)
            usage = resp.get("usage", usage)
            # If call_llm fell back to the secondary pair, log what actually ran.
            provider, model = resp.get("provider") or provider, resp.get("model") or model
            reply = score_claims.settle(_read_reply(resp, cv_texts, cfg), getattr(job, "candidate", None), cv_texts,
                                        blockers=cfg.depth == "full" and scoring_context.asks_blocker_evidence(cfg.schema))
            error = None
        except score_validate.ReplyInvalid as e:
            error = str(e)
            correction = "\n\n" + score_validate.correction(e.problems)
            if resp.get("truncated"):
                max_tokens *= 2
            # Never the reply itself: it repeats the résumé.
            logger.warning(f"Job {job.id}: scoring reply {attempt}/2 not usable ({len(resp.get('text') or '')} characters): {error}")
        except Exception as e:
            error = str(e) or type(e).__name__
            logger.error(f"LLM call failed: {scrub(e)}")
            raise ScoringFailed(error)
        finally:
            try:
                log_llm_call(
                    purpose="score_full" if cfg.depth == "full" else "score_light",
                    provider=provider,
                    model=model,
                    usage=usage,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    job_id=getattr(job, "id", None),
                    success=error is None,
                    error=error,
                )
            except Exception as e:
                logger.warning(f"log_llm_call failed in scorer (non-fatal): {e}")
        if reply is not None:
            from backend.job_monitor import current_run_id
            meta = {
                "provider": provider, "model": model, "run_id": current_run_id(),
                "truncated": cut["truncated"],
                "validation": score_validate.STANDARD if cfg.standard else score_validate.CUSTOM,
                "authorization_raised": raised,
                "context_hash": context_hash(getattr(job, "candidate", None), raised),
                "posting_hash": getattr(job, "posting_hash", None),
                "rubric_hash": rubric_hash(cfg.rubric), "schema_hash": schema_hash(cfg.schema),
            }
            if reply["_notes"]:
                meta["notes"] = reply["_notes"]
            return {**reply, "_meta": {label: dict(meta) for label in reply["scores"]}}
    raise ScoringFailed(error)


async def _score_job_inner(job: Job, cv_texts: dict, db=None, depth="light", preloaded_text: str = None) -> dict:
    """Inner scoring logic (called under the semaphore); returns a dict on success, or None for either an intentional skip (no text/CVs — callers must pre-check before calling) or a transient LLM failure that should be retried next pass, whose reason is left on `job.scoring_error`.

    Besides the model's fields a result carries `_reports` ({label: report}, the résumés this run
    describes), `_scoring_report` (the best one's) and `_meta` ({label: provenance}), which
    score_meta.apply_score_result stores."""
    job_text = preloaded_text or await _get_job_text(job, db)
    if not job_text:
        logger.warning(f"Job {job.id} has no text (description, cache, or live), skipping scoring")
        return None

    if len(cv_texts) < 1:
        logger.info("No base résumés, skipping scoring")
        return None

    depth = "full" if depth == "full" else "light"
    # Read prompts + model from settings (quick DB read, released immediately)
    settings_db = db or SessionLocal()
    try:
        cfg = _scoring_config(settings_db, depth)
    finally:
        if not db:
            settings_db.close()

    # One call for all, as ever; with scoring_full_scope = each, a Full run makes one per résumé,
    # one after the other under the slot this job already holds.
    each = depth == "full" and cfg.each and len(cv_texts) > 1
    groups = [{label: text} for label, text in cv_texts.items()] if each else [cv_texts]

    results, failures = [], []
    for group in groups:
        try:
            results.append(await _assess(job, group, job_text, cfg))
        except ScoringFailed as e:
            failures.append(f"{e} (résumé {next(iter(group))})" if each else str(e))

    if failures:
        reason = "; ".join(failures)
        # The caller turns None into the string "Scoring failed", which launch_background would
        # otherwise record as a successful run — a provider outage then shows green in Stats
        # (R4-T1-28).
        from backend.job_monitor import mark_run_failed
        mark_run_failed(f"Scoring failed: {reason}")
        if not results:
            job.scoring_error = reason
            return None

    merged = {"scores": {}, "_reports": {}, "_meta": {}}
    for r in results:
        merged["scores"].update(r["scores"])
        merged["_meta"].update(r["_meta"])
        report = {key: r[key] for key in REPORT_KEYS if key in r} if depth == "full" else {}
        if report:
            merged["_reports"][r["best_cv"]] = report
    top_label, _ = run_best(merged)
    of_best = next(r for r in results if top_label in r["scores"])
    best_cv = of_best["best_cv"]
    merged = {**{k: v for k, v in of_best.items() if k != "_notes"}, **merged, "best_cv": best_cv}
    if best_cv in merged["_reports"]:
        merged["_scoring_report"] = merged["_reports"][best_cv]
    if failures:
        merged["_partial_error"] = "; ".join(failures)
    return merged


# A "New job" alert is for a job found this recently. Scoring follows the hourly scrape, so a
# new job is scored within minutes; a row without scores that is older was put back in the
# feed by a data change. On 2026-11-29 the posting-key migration (readers v11) returned 177
# hidden copies with status "new", and their first scoring sent 22 alerts for jobs found
# weeks before, most of them skipped or applied to under another copy.
ALERT_MAX_AGE_HOURS = 24


def _alert_due(job: Job, status: str) -> bool:
    """True when a scored job gets a "New job" alert: the new-job pass only (a saved job is
    not new) and a job found within ALERT_MAX_AGE_HOURS. A job with no discovery time keeps
    the alert."""
    from datetime import datetime, timedelta, timezone
    if status != "new":
        return False
    found = job.discovered_at
    if found is None:
        return True
    if found.tzinfo is None:            # SQLite returns naive UTC
        found = found.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - found <= timedelta(hours=ALERT_MAX_AGE_HOURS)


def _alert_snapshot(job: Job):
    """Detached copy of the fields `telegram.send_job_alert` reads.

    The alert is an HTTP round trip, so it is sent after the session closes; a
    committed ORM instance would have its attributes expired by then.
    """
    from types import SimpleNamespace
    return SimpleNamespace(
        id=job.id, company=job.company, title=job.title, url=job_link(job),
        location=job.location, remote=job.remote,
        salary_min=job.salary_min, salary_max=job.salary_max,
        h1b_verdict=job.h1b_verdict,
        h1b_company_lca_count=job.h1b_company_lca_count,
        h1b_company_approval_rate=job.h1b_company_approval_rate,
        h1b_jd_flag=job.h1b_jd_flag, h1b_jd_snippet=job.h1b_jd_snippet,
        # By name, as the alert shows them (stored by résumé id, score_keys.py).
        cv_scores=_display_scores(job),
    )


def _display_scores(job) -> dict:
    from sqlalchemy.orm import object_session
    from backend.analyzer.score_keys import display, resume_names
    sess = object_session(job)
    names = resume_names(sess) if sess is not None else {}
    return display(dict(job.cv_scores or {}), None, None, getattr(job, "cv_score_names", None), names)[0] or {}


def _find_company_for_job(db, job: Job):
    """Find the Company record matching a job's company name or alias (case-insensitive)."""
    from backend.models.db import find_company_by_name
    return find_company_by_name(db, job.company)


def unscored_filter():
    """SQL predicate for "this job carries no scores yet".

    Job.cv_scores is Column(JSON), which Postgres builds as native `json`,
    and Postgres has no `json = jsonb` operator. Compare the rendered text
    instead -- the same predicate /api/jobs/feed-stats uses. A `'{}'::jsonb`
    literal here raises UndefinedFunction and fails the whole scoring pass.
    """
    from sqlalchemy import cast, Text
    return (Job.cv_scores == None) | (cast(Job.cv_scores, Text) == "{}")


# QA F6 / R4-01: job ids a running sweep has picked and not yet finished with. Two sweeps
# can overlap (a manual run's sweep and the scheduled one, or the saved-job pass and the
# new-job pass of one account); each takes only jobs nobody holds, so a job is never sent
# to the LLM twice. The claim is taken in the same synchronous step as the batch query (no
# await in between), which is atomic on the one event loop, and released when the sweep
# ends. Job ids are UUIDs, unique across accounts, so one set serves every account.
_sweep_claims: set = set()


def claimed_jobs() -> frozenset:
    return frozenset(_sweep_claims)


# A search that finds a job another one brought in has it scored while it is this new to the feed.
LATER_FINDER_DAYS = 7


def _due(db, status: str):
    """SQL predicate for the jobs an automatic pass takes besides being unscored: the saved ones,
    or those with this status whose company, or any search that found them, scores its jobs. None
    when nothing does."""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import and_, func, or_, select
    from backend.models.db import Company, JobSighting, Search
    if status == "saved":
        return Job.saved == True
    names = set()
    for c in db.query(Company).filter(Company.auto_scoring_depth.in_(["light", "full"])).all():
        names.update(n.lower() for n in (c.name, *(c.aliases or [])))
    searches = [sid for (sid,) in db.query(Search.id).filter(Search.auto_scoring_depth.in_(["light", "full"]))]
    found = []
    if names:
        found.append(func.lower(Job.company).in_(list(names)))
    if searches:
        # The job names the first search only; the others are in its sightings. Those count for a
        # recent job that passed their own filters: scoring costs money, and the first runs after
        # an upgrade meet every old posting of the feed again.
        recent = datetime.now(timezone.utc) - timedelta(days=LATER_FINDER_DAYS)
        found += [Job.search_id.in_(searches),
                  and_(Job.discovered_at >= recent,
                       Job.id.in_(select(JobSighting.job_id).where(JobSighting.search_id.in_(searches),
                                                                   JobSighting.kept.is_(True))))]
    return and_(Job.status == status, or_(*found)) if found else None


def pass_due(new_jobs: int) -> bool:
    """Whether a scrape is followed by a scoring pass: it brought new jobs, or some are waiting for
    one, because the limit left them or because a search that scores found a job another one had
    brought in."""
    if new_jobs > 0:
        return True
    db = SessionLocal()
    try:
        due = _due(db, "new")
        return due is not None and db.query(Job.id).filter(unscored_filter(), _retry_due(), due).first() is not None
    finally:
        db.close()


def _pass_limit(db) -> int:
    """`scoring_max_jobs_per_pass`; 0 = no limit, also when it cannot be read."""
    try:
        return max(0, int(str(get_setting(db, "scoring_max_jobs_per_pass", "0")).strip()))
    except (TypeError, ValueError):
        return 0


def _companies_by_name(db) -> dict:
    """{lower-case name or alias: Company}; a name wins over another company's alias."""
    from backend.models.db import Company
    rows, out = db.query(Company).all(), {}
    for c in rows:
        out.setdefault(c.name.lower(), c)
    for c in rows:
        for alias in c.aliases or []:
            out.setdefault(alias.lower(), c)
    return out


async def analyze_unscored_jobs(status: str = "saved"):
    """Score all unscored jobs against uploaded CVs in batches of 20; status='saved' scores saved jobs, status='new' scores new jobs from auto_scoring_depth != 'off' entities only.

    With `scoring_max_jobs_per_pass` set, the passes one run makes for the same status score at
    most that many jobs together; the rest wait for the next run, which says how many they are.

    Every phase owns a short session and closes it before anything is awaited
    over the network: read the batch -> (fetch missing pages) -> LLM -> write.
    A batch used to hold one connection from the first query to the last commit,
    LLM calls included, so a slow provider pinned a pooled connection for the
    whole run.

    A job another sweep is scoring right now is left to that sweep (`_sweep_claims`).
    """
    # Jobs this pass has already handled. A transient LLM failure leaves
    # cv_scores NULL on purpose (so the next pass retries), which without this
    # would make the `while True` loop re-select the same batch forever. These are
    # also exactly the claims this pass holds.
    attempted: set = set()
    try:
        await _analyze_unscored_jobs(status, attempted)
    finally:
        _sweep_claims.difference_update(attempted)


# A provider outage is retried on the next pass. A reply that failed its checks twice cost two calls
# and would most likely fail again, so the sweep leaves that job alone for a day; scoring it by
# hand always works.
INVALID_REPLY_WAIT_HOURS = 24


def _retry_due():
    """SQL predicate: the job's last attempt, if it failed, may be repeated by a sweep now."""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import or_
    since = datetime.now(timezone.utc) - timedelta(hours=INVALID_REPLY_WAIT_HOURS)
    return or_(Job.score_error.is_(None), Job.score_error_at.is_(None), Job.score_error_at < since,
               Job.score_error.notlike(f"{score_validate.INVALID_REPLY}%"))


# QA V-05: an account without base résumés is a normal state (a member that copied
# only companies), not a problem. Say so once at info per account, then stay quiet
# (debug) on every later tick until a base résumé appears.
NO_BASE_RESUMES_MESSAGE = "No base résumés in this account, skipping the scoring pass"
_no_resume_logged: set = set()


def _account_key():
    from backend.accounts.context import current_account
    return current_account.get()


def _log_no_base_resumes():
    key = _account_key()
    if key in _no_resume_logged:
        logger.debug(NO_BASE_RESUMES_MESSAGE)
        return
    _no_resume_logged.add(key)
    logger.info(NO_BASE_RESUMES_MESSAGE)


async def _analyze_unscored_jobs(status: str, attempted: set):
    from backend.job_monitor import current_run

    batch_size = 20
    total_scored = 0

    # -- Phase 0: per-run constants (short session, no network) --------------
    db = SessionLocal()
    try:
        default_cv_texts = _get_default_resume(db) or _get_resume_texts(db)
        if not default_cv_texts:
            _log_no_base_resumes()
            return
        _no_resume_logged.discard(_account_key())
        candidate = scoring_context.load_candidate(db)

        # For "new" jobs, only score those from entities with auto_scoring_depth != 'off'
        due = _due(db, status)
        if due is None:
            logger.info("No entities with auto_scoring_depth enabled, skipping new job analysis")
            return

        # Per-run constants -- hoisted out of the per-job loop (were re-queried per job)
        default_depth = get_setting(db, "scoring_default_depth") or "light"
        alert_threshold = int(get_setting(db, "fit_score_threshold", "60"))
        limit = _pass_limit(db)
    finally:
        db.close()

    # One run may make several passes (after its companies, after its searches): one limit for all.
    run, pass_key = current_run(), (_account_key(), status)
    scored = run.auto_scored.get(pass_key, 0) if run else 0

    def unscored_due(query):
        """The jobs this pass may still take, newest first, a job that failed before last."""
        query = query.filter(unscored_filter(), _retry_due(), due)
        # Our own handled jobs plus everything another sweep holds right now.
        skip = attempted | _sweep_claims
        if skip:
            query = query.filter(Job.id.notin_(list(skip)))
        return query.order_by(Job.score_error_at.isnot(None), Job.discovered_at.desc().nullslast(), Job.id)

    while not limit or scored < limit:
        # -- Phase 1 (short session, no network): pick a batch, resolve the CV
        # set, the depth and whatever text is already on the row. Jobs with no
        # text and no URL get their _skipped sentinel here. ------------------
        to_score = []     # (job_ref, cv_texts, depth, preloaded_text)
        needs_fetch = []  # (job_ref, cv_texts, depth, url)
        db = SessionLocal()
        try:
            unscored = unscored_due(db.query(Job)).limit(
                min(batch_size, limit - scored) if limit else batch_size).all()
            if not unscored:
                break
            # Claim the batch before anything is awaited (R4-01).
            for job in unscored:
                attempted.add(job.id)
                _sweep_claims.add(job.id)

            logger.info(f"Analyzing batch of {len(unscored)} unscored jobs (total so far: {total_scored})")

            companies, finders, selections = _companies_by_name(db), finders_of(db, unscored), {}
            for job in unscored:
                company = companies.get((job.company or "").strip().lower())
                found_by = finders[job.id]
                cv_texts = _texts_for_job(db, company, found_by, default_cv_texts, selections)

                if status == "saved":
                    depth = "full"  # Saved jobs always get full report
                elif company and company.auto_scoring_depth in ("light", "full"):
                    depth = company.auto_scoring_depth
                elif found_by and _rank(found_by[0]):
                    depth = found_by[0].auto_scoring_depth
                else:
                    depth = default_depth

                # Detached snapshot of the facts a prompt names: phases 2-3 run with
                # this session closed.
                job_ref = scoring_context.detach_job(job, candidate)

                # Pre-check for job text so a permanent "no JD" condition gets a
                # sentinel here, distinct from a transient LLM failure inside score_job_sync.
                preloaded_text = _job_text_from_row(job)
                if preloaded_text:
                    to_score.append((job_ref, cv_texts, depth, preloaded_text))
                elif job_link(job):
                    needs_fetch.append((job_ref, cv_texts, depth, job_link(job)))
                else:
                    job.cv_scores = {SKIPPED: "no_text_available"}
                    job.best_cv_score = None
                    total_scored += 1
            db.commit()  # persist sentinels
        finally:
            db.close()

        # -- Phase 1b: live page fetches, with no connection held -------------
        if needs_fetch:
            no_text_ids = []
            for (job_ref, cv_texts, depth, url) in needs_fetch:
                job_ref, fetched = await fetch_text_for(job_ref, url)
                if fetched:
                    to_score.append((job_ref, cv_texts, depth, fetched))
                else:
                    no_text_ids.append(job_ref.id)
                    total_scored += 1
            if no_text_ids:
                db = SessionLocal()
                try:
                    for j in db.query(Job).filter(Job.id.in_(no_text_ids)).all():
                        j.cv_scores = {SKIPPED: "no_text_available"}
                        j.best_cv_score = None
                    db.commit()
                finally:
                    db.close()

        # A job without a text costs nothing, so it does not count against the limit.
        scored += len(to_score)
        if run:
            run.auto_scored[pass_key] = scored

        # -- Phase 2 (parallel): LLM calls, no session anywhere. Concurrency is
        # capped by the scoring gate. ----------------------------------------
        results = await asyncio.gather(
            *[score_job_sync(j, c, db=None, depth=d, preloaded_text=t)
              for (j, c, d, t) in to_score],
            return_exceptions=True,
        )

        # -- Phase 3 (short session): apply results. Alerts are collected here
        # and sent after the session closes -- Telegram is an HTTP round trip.
        alerts = []
        db = SessionLocal()
        try:
            ids = [jr.id for (jr, _c, _d, _t) in to_score]
            job_map = {}
            if ids:
                # Locked, in one order, until the commit below: another run of the same job
                # (a manual one, a tailored copy's) merges into the same JSON columns.
                job_map = {j.id: j for j in db.query(Job).filter(Job.id.in_(ids))
                           .order_by(Job.id).with_for_update().all()}

            for (job_ref, cv_texts, depth, _t), result in zip(to_score, results):
                job = job_map.get(job_ref.id)
                if job is None:
                    logger.warning(f"Job {job_ref.id} disappeared mid-run - result dropped")
                    total_scored += 1
                    continue
                if isinstance(result, BaseException):
                    logger.warning(
                        f"Job {job_ref.id} ({job_ref.company} - {job_ref.title}): scoring raised "
                        f"{type(result).__name__}: {result} - transient, will retry next pass"
                    )
                    note_failure(job, f"Scoring failed ({type(result).__name__})")
                elif apply_score_result(job, result, cv_texts, depth):
                    _best_label, best_score = run_best(result)
                    score_summary = ", ".join(f"{k}={v}" for k, v in result["scores"].items())
                    logger.info(
                        f"Scored {job.company} - {job.title}: "
                        f"{score_summary}, Best={result.get('best_cv', '')}"
                    )

                    # Check if should trigger Telegram alert (threshold hoisted above loop)
                    if best_score >= alert_threshold and _alert_due(job, status):
                        alerts.append((_alert_snapshot(job), best_score))
                else:
                    # Failure (or a result with no score in it): do NOT persist a _skipped
                    # sentinel, so a later pass retries this job (_retry_due).
                    note_failure(job, getattr(job_ref, "scoring_error", None) or "Scoring failed")
                    logger.warning(
                        f"Job {job.id} ({job.company} - {job.title}): no score this pass, will be retried")

                total_scored += 1
            db.commit()  # one commit per batch
        finally:
            db.close()

        for snapshot, best_score in alerts:
            try:
                from backend.notifier.telegram import send_job_alert
                await send_job_alert({"job": snapshot, "best_score": best_score})
            except Exception as e:
                logger.error(f"Failed to send Telegram alert: {e}")

    db = SessionLocal()
    try:
        done = f"{total_scored} jobs processed"
        if limit:
            waiting = {job_id for (job_id,) in unscored_due(db.query(Job.id))}
            if waiting:
                done += f", {len(waiting)} wait for the next pass (at most {limit} a pass)"
            if run:
                run.scoring_waiting[pass_key] = waiting
        logger.info(f"Analysis pipeline complete: {done}")
        from backend.activity import log_activity
        log_activity("cv_score", f"Resume scoring complete: {done}", db=db)
        db.commit()
    finally:
        db.close()


async def score_single_job(job_id: str, cv_ids: list = None, depth: str = "full"):
    """Re-run CV analysis for a job, optionally against specific CV IDs.

    Sessions are opened and closed per phase: read → (live fetch) → LLM → write.
    No connection is held while the page fetch or the LLM call is awaited, so N
    queued scoring tasks cost N coroutines rather than N pooled connections.
    Returns a one-line summary stored as JobRun.result_summary.
    """
    # ── Phase 1: Read job + CVs from DB, then release connection ──
    db = SessionLocal()
    try:
        job = db.query(Job).filter(Job.id == job_id).first()
        if not job:
            logger.error(f"Job {job_id} not found")
            return "Job not found"

        job_title = job.title
        job_company = job.company
        job_url = job_link(job)

        if cv_ids:
            cv_texts = _cv_texts_for_ids(db, cv_ids)
        else:
            cv_texts = _default_texts_for(db, job)
        if not cv_texts:
            logger.warning(
                "score_single_job: empty cv_texts (job=%s, cv_ids=%r) — nothing to score against",
                job_id, cv_ids,
            )
            return "No resumes to score against"

        # Text already on the row; the live fetch (below) happens with no session.
        job_text = _job_text_from_row(job)
        job_ref = scoring_context.detach_job(job, scoring_context.load_candidate(db))
    finally:
        db.close()

    # ── Phase 1b: live page fetch, with the connection already released ──
    if not job_text:
        job_ref, job_text = await fetch_text_for(job_ref, job_url)
    if not job_text:
        logger.warning(f"Job {job_id} has no text, skipping scoring")
        record_failure(job_id, "The posting has no text to score")
        return "No job text to score"

    # ── Phase 2: LLM scoring (no DB connection held) ──
    result = await score_job_sync(job_ref, cv_texts, db=None, depth=depth, preloaded_text=job_text)
    if not result:
        record_failure(job_id, getattr(job_ref, "scoring_error", None) or "Scoring failed")
        return "Scoring failed"

    # ── Phase 3: Save results back to DB ──
    db = SessionLocal()
    try:
        job = locked_job(db, job_id)
        if not job:
            return "Job disappeared mid-run"

        if not apply_score_result(job, result, cv_texts, depth):
            logger.warning(f"Job {job_id}: rescore result has invalid scores — not persisting")
            note_failure(job, "Scoring failed")
            db.commit()
            return "Malformed LLM response - not persisted"
        db.commit()

        from backend.activity import log_activity
        best_name, best = run_best(result)
        log_activity("cv_score", f"Scored job '{job_title}' at {job_company}: best={best}", company=job_company)

        # Returned string becomes JobRun.result_summary (Stats -> Run history): this run's best,
        # which need not be the job's best over earlier runs.
        return f"{job_title} - best {best} ({best_name}), {depth}"
    finally:
        db.close()


def locked_job(db, job_id):
    """The job, locked until the caller commits. Two runs of one job (another résumé, a tailored
    copy) both read, merge and write whole JSON columns; without the lock the later commit drops
    the earlier score. SQLite has no row locks and one writer, so nothing changes there."""
    return db.query(Job).filter(Job.id == job_id).with_for_update().first()


def record_failure(job_id, reason: str) -> None:
    """Store why a run failed on its job, in a short session of its own. Never raises: the run
    has already failed, and its own error is the one to report."""
    db = SessionLocal()
    try:
        job = locked_job(db, job_id)
        if job is not None:
            note_failure(job, reason)
            db.commit()
    except Exception as e:
        db.rollback()
        logger.warning(f"Job {job_id}: could not record the scoring failure: {e}")
    finally:
        db.close()
