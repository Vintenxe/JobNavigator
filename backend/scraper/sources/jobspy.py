"""JobSpy-backed keyword search source — searches LinkedIn, Indeed, ZipRecruiter, Google Jobs.

One query is one scrape_jobs() call, which asks its boards at the same time. A search makes one
query, or one per (term, employment type) when it lists several (query_plan.py); the queries go
one after another. Run and Test share every step up to the decision what to keep:

    plan_requests -> fetch_answers -> merge_answers -> filter_rows -> pick_new

then the run stores the result (`_store`) and the Test describes it (`preview`)."""
import asyncio
import logging
import re
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.exc import IntegrityError

from backend.countries import DEFAULT_COUNTRY, compose_location
from backend.models.db import (
    SessionLocal, ScrapeLog, Search, Job, get_existing_external_ids, get_global_title_exclude,
)
from backend.scraper import query_plan
from backend.scraper._shared import cooldown, run_control
from backend.scraper._shared.dedup import make_external_id, make_content_hash, mark_ignored
from backend.scraper._shared.job_facts import normalize_currency
from backend.scraper._shared.posting_links import counts_as_new, employer_link
from backend.scraper._shared.postings import is_short_link, resolve_short_link
from backend.scraper._shared.filters import build_search_exclude_sets, include_hit, include_pattern
from backend.scraper._shared.sightings import FILTER, Seen, note_sightings

logger = logging.getLogger("jobnavigator.scraper.sources.jobspy")

# results_wanted counts per query and per board. A stored value is not bounded (old searches
# hold any number), so the request is.
MAX_RESULTS_PER_QUERY = 1000
# New jobs one run of a search with several queries may add when it sets no `group_budget`.
DEFAULT_GROUP_BUDGET = 500
# A Test with several queries: fewer results per query and an earlier end, because the page
# waits for it.
PREVIEW_RESULTS_PER_QUERY = 25
PREVIEW_SECONDS = 270


class _NoSearchInLogs(logging.Filter):
    """The library logs a failed request with its URL, and that names the term and the place
    searched for: in the query string, or in the path (Bayt). Glassdoor also names a place it
    does not know."""

    def filter(self, record: logging.LogRecord) -> bool:
        text = re.sub(r"\b(url: )\S+", r"\1(left out)", record.getMessage())
        text = re.sub(r"\?[^\s)\"']+", "", text)
        record.msg, record.args = re.sub(r"\blocation '.*' not found", "location not found", text), ()
        return True


# One logger per board module, each with the filter: one on the parent "jobspy" does not see them.
for _module in ("linkedin", "indeed", "ziprecruiter", "google", "glassdoor", "bayt", "naukri", "bdjobs"):
    logging.getLogger(f"jobspy.{_module}").addFilter(_NoSearchInLogs())


def _clean(v):
    """Null-safe scalar → clean string, or None when empty; a bare str(cell) on a pandas NaN yields the literal text 'nan', which passes emptiness checks downstream and broke resume tailoring."""
    import pandas as pd
    try:
        if v is None or pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass  # non-scalar (list/array) — fall through and stringify
    s = str(v).strip()
    return s or None


def _jobspy_yearly(interval, *amounts) -> bool:
    """True when a JobSpy row's pay may be stored as a yearly salary: its interval is yearly or
    unstated, and each amount given is at least 1000 (JobSpy runs without enforce_annual_salary,
    so an hourly row carries the hourly figure). Not annualised, as no source does that."""
    unit = (_clean(interval) or "yearly").lower()
    if unit not in ("yearly", "annual", "year"):
        return False
    try:
        return all(float(a) >= 1000 for a in amounts if _clean(a) is not None)
    except (TypeError, ValueError):
        return False


def _in_usd(row, search) -> bool:
    """Whether a row's pay may go into the yearly USD columns. A stated currency decides. Without
    one (Indeed and Glassdoor may leave it out, ZipRecruiter writes "UNSPECIFIED", a bare "$" is
    several currencies) only a US row of a US search is taken as USD."""
    stated = (_clean(row.get("currency")) or "").upper()
    if stated in ("USD", "US$"):
        return True
    if stated not in ("", "$", "UNSPECIFIED"):
        return False
    from backend.countries import normalize_country, split_country_suffix
    searched = normalize_country(getattr(search, "country", None) or DEFAULT_COUNTRY)
    return searched == "usa" and split_country_suffix(_clean(row.get("location")))[1] in (None, "usa")


def _row_facts(row) -> dict:
    """What the board states about the posting, for job_facts.apply_job_facts. The employment
    type is the row's own: which query returned it proves nothing about the job."""
    return {"pay_min": row.get("min_amount"), "pay_max": row.get("max_amount"),
            "pay_currency": _clean(row.get("currency")), "pay_period": _clean(row.get("interval")),
            "employment_type": _clean(row.get("job_type")), "posted_at": row.get("date_posted")}


def _apply_h1b_inline(job, db=None, company_lookup=None, phrases=None, loop=None) -> None:
    """Sync-safe H-1B JD scan: runs check_job_h1b in an event loop for asyncio.to_thread() workers; batch callers should pass a shared `loop` plus `company_lookup`/`phrases` to skip per-job DB lookups."""
    import asyncio as _asyncio
    from backend.analyzer.h1b_checker import check_job_h1b

    try:
        own_loop = loop is None
        if own_loop:
            loop = _asyncio.new_event_loop()
        try:
            loop.run_until_complete(check_job_h1b(job, db=db, company_lookup=company_lookup, phrases=phrases))
        finally:
            if own_loop:
                loop.close()
    except Exception as e:
        logger.warning(f"_apply_h1b_inline failed for job {getattr(job, 'id', '?')}: {e}")


# A board that fails does not stop the others; jobspy (1.4+) names each failed board and its
# error in `jobs_df.attrs["errors"]`, keyed by the same site values we pass in `site_name`.


def _condense_error(msg: str) -> str:
    """"ZipRecruiter response status code 403" -> "403"; anything else trimmed. A connection
    error names the URL it asked for, search term included: that part is cut."""
    text = " ".join(str(msg).split())
    text = re.sub(r"\?\S+", "", text.split(" with url: ")[0])
    m = re.search(r"(?<!port=)\b([45]\d\d)\b", text)
    if m:
        return m.group(1)
    return text[:120]


# Known blocks: the board refuses this scraper on every measured run, and no query
# change helps. Each signature maps to a stable text. Every other failure keeps
# its condensed text, so a failure nobody diagnosed stays visible as it is.
# The frontend flags the same two boards in frontend/src/sourceBlocks.js.
ZIP_RECRUITER_REDIRECTED = "the US site redirects this location to a regional ZipRecruiter site, which this scraper does not read: HTTP 307"
ZIP_RECRUITER_BLOCKED = "the server refuses the requests that this scraper sends: HTTP 403"
# The capture sees the log line, not the page. A real page with zero jobs logs the
# same error, so the Google text names the likely cause, not a certain one.
GOOGLE_BLOCKED = "the server returned no job data, which is usually a JavaScript check page that this scraper cannot read"
_KNOWN_BLOCKS = {
    # jobspy/ziprecruiter/__init__.py logs only "response status code <n>" at ERROR,
    # without the body. From an EU address the US site answers 307 to its .de site.
    "zip_recruiter": [
        (re.compile(r"response status code 307\b", re.I), ZIP_RECRUITER_REDIRECTED),
        (re.compile(r"response status code 403\b", re.I), ZIP_RECRUITER_BLOCKED),
    ],
    # jobspy/google/__init__.py fails with this when page 1 has neither jobs nor a cursor
    # ("no job data returned" since 1.4, "returned no job data" before).
    "google": [(re.compile(r"returned no job data|no job data returned", re.I), GOOGLE_BLOCKED)],
}


def _describe_error(key: str, msg: str) -> str:
    """The stable text for a known block signature of this board, else _condense_error(msg)."""
    for signature, text in _KNOWN_BLOCKS.get(key, ()):
        if signature.search(str(msg)):
            return text
    return _condense_error(msg)


def _board_errors(errors: dict, jobs_df, sources) -> dict:
    """The board errors to report for one scrape_jobs() call: only the boards this run asked for.

    A Google board that returned rows was not blocked, so a "no job data" error
    on it is dropped (cross-talk from another run, or a later page). A different
    Google failure keeps its text.
    """
    returned = set()
    if jobs_df is not None and not jobs_df.empty and "site" in jobs_df.columns:
        returned = {str(s).lower() for s in jobs_df["site"].unique()}
    return {k: v for k, v in (errors or {}).items()
            if k in sources and not (k == "google" and v == GOOGLE_BLOCKED and k in returned)}


def _errors_of(jobs_df) -> dict:
    """{board: text} for each board that failed in one scrape_jobs() call."""
    raw = (getattr(jobs_df, "attrs", None) or {}).get("errors") or {}
    return {str(site).lower(): _describe_error(str(site).lower(), msg) for site, msg in raw.items()}


def jobspy_kwargs(search, proxy_url: str = None, query=None) -> dict:
    """The scrape_jobs() arguments for one query of a keyword search (the run and Test share
    them); without `query`, for the search's own literal term.

    jobspy 1.4 rejects a country it does not know with a ValueError for the whole call; a
    search saved with a country it has since dropped says so instead of searching the US.
    """
    from backend.countries import normalize_country
    if query is None:
        query = query_plan.Query(search.search_term or "", search.job_type or "fulltime",
                                 tuple(s for s in (search.sources or []) if s != "direct"))
    country = normalize_country(search.country or DEFAULT_COUNTRY)
    if country is None:
        raise ValueError(f"Indeed has no site for the country {search.country!r} any more; "
                         f"pick another country for this search")
    kwargs = {
        "site_name": list(query.sources),
        "search_term": query.term,
        "location": compose_location(search.location, search.country),
        "results_wanted": max(1, min(search.results_wanted or 50, MAX_RESULTS_PER_QUERY)),
        "hours_old": search.hours_old or 24,
        "job_type": query.job_type,
        "country_indeed": country,
        "verbose": 2,
    }
    if search.is_remote is not None:
        kwargs["is_remote"] = search.is_remote
    if proxy_url:
        kwargs["proxies"] = [proxy_url]
    return kwargs


# Boards whose `is_remote` reads the board's own remote tag (python-jobspy 1.4.1): Indeed's
# remote attribute unless it is also tagged hybrid, Glassdoor's remoteWorkTypes, ZipRecruiter's
# locationTypes. LinkedIn and Google still guess it from the title, location or text, which
# marked "remote state" (Terraform) remote, so theirs stays unused.
_TAGGED_REMOTE_BOARDS = frozenset({"indeed", "glassdoor", "zip_recruiter"})


def _structured_arrangement(row, site: str):
    """What the board itself says about the work arrangement, for apply_arrangement_to_job.

    Naukri's `work_from_home_type` names it; a tagged board's `is_remote` True means remote.
    False only means "not tagged remote", so it is no answer (None) and the JD cascade decides.
    """
    wfh = _clean(row.get("work_from_home_type"))
    if wfh:
        return wfh
    if site in _TAGGED_REMOTE_BOARDS and str(row.get("is_remote")) == "True":
        return True
    return None


def _employer_link(row, url: str, loop):
    """The employer's own posting for a JobSpy row (`job_url_direct`: Indeed, ZipRecruiter,
    Naukri and BDJobs fill it when the job is not hosted on the board), or None.

    A short link (grnh.se) is followed first, on the run's event loop; a link that names
    no known employer system is kept only when it leaves the board's own site.
    """
    from urllib.parse import urlparse
    direct = _clean(row.get("job_url_direct"))
    if not direct or not direct.startswith(("http://", "https://")):
        return None
    if is_short_link(direct):
        try:
            direct = loop.run_until_complete(resolve_short_link(direct))
        except Exception as e:
            logger.debug(f"Short link {direct} not resolved: {e}")
    link = employer_link(direct)
    if link:
        return link
    board = (urlparse(url).hostname or "").removeprefix("www.")
    host = (urlparse(direct).hostname or "").removeprefix("www.")
    return direct if host and host != board and not host.endswith("." + board) else None


async def _unless(ended, coro) -> None:
    """Run `coro`, cancelled soon after `ended()` turns true."""
    task = asyncio.ensure_future(coro)
    while not task.done():
        await asyncio.wait({task}, timeout=0.5)
        if ended():
            task.cancel()
    if not task.cancelled():
        task.result()


def _fill_linkedin_descriptions(jobs_df, existing_ids, loop, ended=lambda: False) -> int:
    """JobSpy's LinkedIn rows carry no description (its per-job fetch is off): new ones get it
    from LinkedIn's public job page (no account), paced, before they are stored. Writes into
    jobs_df; returns how many were filled. `ended()` true stops it with what it has."""
    from backend.scraper._shared.employer_text import missing_descriptions
    if jobs_df is None or jobs_df.empty or "site" not in jobs_df.columns:
        return 0
    todo = []
    for idx, row in jobs_df.iterrows():
        url = _clean(row.get("job_url")) or ""
        if str(row.get("site", "")).lower() != "linkedin" or _clean(row.get("description")) or not url:
            continue
        if make_external_id(_clean(row.get("company")) or "", _clean(row.get("title")) or "", url) in existing_ids:
            continue
        todo.append({"idx": idx, "url": url, "description": None})
    if not todo:
        return 0
    loop.run_until_complete(_unless(ended, missing_descriptions(todo)))
    if "description" not in jobs_df.columns:
        jobs_df["description"] = None
    jobs_df["description"] = jobs_df["description"].astype(object)
    for t in todo:
        if t["description"]:
            jobs_df.at[t["idx"], "description"] = t["description"]
    return sum(1 for t in todo if t["description"])


def apply_title_filters(jobs_df, include_keywords: list, exclude_keywords: list):
    """Filter jobs by title include/exclude keywords (whole-word matching); returns (kept_df, rejected_df)."""
    import pandas as pd

    if jobs_df is None or jobs_df.empty:
        return jobs_df, pd.DataFrame()

    mask = pd.Series(True, index=jobs_df.index)

    if include_keywords:
        pattern = "|".join(include_pattern(kw) for kw in include_keywords)
        mask &= jobs_df["title"].str.contains(pattern, case=False, na=False, regex=True)

    if exclude_keywords:
        pattern = "|".join(r'\b' + re.escape(kw) + r'\b' for kw in exclude_keywords)
        mask &= ~jobs_df["title"].str.contains(pattern, case=False, na=False, regex=True)

    return jobs_df[mask], jobs_df[~mask]


def apply_company_filter(jobs_df, company_filter: list):
    """Filter to specific companies if filter is non-empty (exact match, case-insensitive)."""
    if not company_filter or jobs_df is None or jobs_df.empty:
        return jobs_df
    cf_set = {cf.lower() for cf in company_filter}
    return jobs_df[jobs_df["company"].str.lower().isin(cf_set)]


def trim_postings(jobs_df, results_wanted: int, hours_old: int,
                  fetched_results: int, fetched_hours: int):
    """Cut a shared fetch (MT-8, made at the largest results_wanted / hours_old among the
    subscribers) down to one account's own values.

    - hours_old: rows whose `date_posted` is older than the account's window are dropped.
      JobSpy dates are day-granular, so the cut is too (a row posted on the cutoff day is
      kept); a row without a date is kept, as JobSpy itself would have returned it.
    - results_wanted: JobSpy's limit is per board, so the first N rows of each board are
      kept, in the order the boards returned them.
    Nothing is touched when the account's values equal the fetched ones."""
    import pandas as pd
    from datetime import timedelta
    if jobs_df is None or jobs_df.empty:
        return jobs_df
    if hours_old and fetched_hours and hours_old < fetched_hours and "date_posted" in jobs_df.columns:
        cutoff = pd.Timestamp((datetime.now(timezone.utc) - timedelta(hours=hours_old)).date())
        posted = pd.to_datetime(jobs_df["date_posted"], errors="coerce")
        jobs_df = jobs_df[posted.isna() | (posted >= cutoff)]
    if results_wanted and fetched_results and results_wanted < fetched_results and not jobs_df.empty:
        if "site" in jobs_df.columns:
            jobs_df = jobs_df.groupby("site", sort=False, group_keys=False).head(results_wanted)
        else:
            jobs_df = jobs_df.head(results_wanted)
    return jobs_df


# ── Asking the boards ────────────────────────────────────────────────────────

@dataclass
class Request:
    """One query, ready to send: nothing in it is a database row, so it can go to the thread."""
    query: query_plan.Query
    kwargs: dict
    key: tuple


@dataclass
class Answer:
    """What one query brought back. `boards`: {board: {"status", "fetched", "error"}} with a
    status of ok | empty | failed | cooldown (left alone after a refusal) | skipped (the run
    ended first)."""
    query: query_plan.Query
    asked_for: int
    frame: object = None
    boards: dict = field(default_factory=dict)


def plan_requests(search, plan, proxy_url: str = None, limit: Optional[int] = None) -> list:
    from backend.scraper.targets import query_key
    out = []
    for query in plan.queries:
        kwargs = jobspy_kwargs(search, proxy_url, query)
        if limit:
            kwargs["results_wanted"] = min(kwargs["results_wanted"], limit)
        out.append(Request(query, kwargs, query_key(search, query)))
    return out


def _last_queries(search) -> list:
    """The per-query entries of this search's last run that has any, in the order it asked."""
    db = SessionLocal()
    try:
        runs = (db.query(ScrapeLog.query_breakdown)
                .filter(ScrapeLog.search_id == search.id, ScrapeLog.query_breakdown.isnot(None))
                .order_by(ScrapeLog.ran_at.desc()).limit(20))
        return next((b["queries"] for (b,) in runs if b and b.get("queries")), [])
    finally:
        db.close()


def _http_status(msg) -> Optional[int]:
    m = re.search(r"status code (\d{3})\b", str(msg or ""))
    return int(m.group(1)) if m else None


def _ask(kwargs: dict, refused: dict) -> tuple:
    """One scrape_jobs() call, without the boards that are to be left alone. Returns (frame or
    None, {board: (status, text)} for each board that gave no answer).

    `refused` ({board: HTTP status}) are the boards that turned this run away already; new
    refusals are added to it. JobSpy reports a failure as text only, so the board's Retry-After
    is not known here and the cooldown uses its own waits."""
    from jobspy import scrape_jobs
    boards = kwargs["site_name"]
    waiting = cooldown.waiting(boards)
    outcomes = {}
    for board in boards:
        if board in waiting:
            outcomes[board] = ("cooldown", cooldown.cooldown_text(waiting[board]))
        elif board in refused:
            outcomes[board] = ("cooldown", f"not asked again in this run after HTTP {refused[board]}")
    ask = [b for b in boards if b not in outcomes]
    if not ask:
        return None, outcomes
    jobs_df = scrape_jobs(**{**kwargs, "site_name": ask})
    raw = {str(b).lower(): msg
           for b, msg in ((getattr(jobs_df, "attrs", None) or {}).get("errors") or {}).items()}
    errors = _board_errors(_errors_of(jobs_df), jobs_df, ask)
    delivered = _site_counts(jobs_df)
    for board in ask:
        status = _http_status(raw.get(board))
        if status in cooldown.REFUSALS:
            # A board that gave some pages first has not refused twice in a row.
            cooldown.refused(board, status, served=bool(delivered.get(board)))
        elif board not in raw:
            cooldown.answered(board)
        # Naukri says 406 for a rate limit; it starts no cooldown but ends this run's requests.
        if status in cooldown.REFUSALS or status == 406:
            refused[board] = status
        if board in errors:
            outcomes[board] = ("failed", errors[board])
    return jobs_df, outcomes


def _site_counts(jobs_df) -> dict:
    """{board: rows} of a frame, before any filter."""
    if jobs_df is None or jobs_df.empty or "site" not in jobs_df.columns:
        return {}
    return {str(site).lower(): int(n) for site, n in jobs_df["site"].value_counts().items()}


def fetch_answers(requests: list, shared=None, control=None) -> list:
    """Send the queries one after another and return an Answer for each.

    `shared` (MT-8) is one `targets.SharedFetch` for a one-query search, or `QueryFetches`: the
    fetch then runs at its own (larger) results_wanted / hours_old and this search takes its
    trimmed copy. With several queries, one that fails leaves the others their results; a
    one-query search raises, as it always did."""
    control = control or run_control.current()
    answers, refused = [], {}
    for i, req in enumerate(requests):
        answer = Answer(req.query, req.kwargs["results_wanted"])
        answers.append(answer)
        reason = ("stopped" if control.stopped
                  else "the run's time was nearly over" if i and control.time_is_short else None)
        if reason:
            answer.boards = {b: {"status": "skipped", "fetched": 0, "error": reason}
                             for b in req.query.sources}
            continue
        control.check()
        wanted, hours = req.kwargs["results_wanted"], req.kwargs["hours_old"]
        try:
            if shared is None:
                jobs_df, outcomes = _ask(req.kwargs, refused)
            else:
                fetch = (shared.for_query(req.key, {"results_wanted": wanted, "hours_old": hours})
                         if hasattr(shared, "for_query") else shared)
                most = max(1, min(fetch.params.get("results_wanted") or wanted, MAX_RESULTS_PER_QUERY))
                longest = fetch.params.get("hours_old") or hours
                jobs_df, outcomes = fetch.get_sync(lambda: _ask(
                    {**req.kwargs, "results_wanted": most, "hours_old": longest}, refused))
                jobs_df = trim_postings(jobs_df, wanted, hours, most, longest)
        except Exception as e:
            if len(requests) == 1:
                raise
            logger.warning(f"JobSpy: query {i + 1} of {len(requests)} failed: {type(e).__name__}")
            jobs_df = None
            outcomes = {b: ("failed", f"the request failed ({type(e).__name__})") for b in req.query.sources}
        answer.frame = jobs_df
        counts = _site_counts(jobs_df)
        unnamed = jobs_df is not None and not jobs_df.empty and not counts
        for board in req.query.sources:
            fetched = counts.get(board, 0)
            status, text = outcomes.get(board) or ("ok" if fetched or unnamed else "empty", None)
            answer.boards[board] = {"status": status, "fetched": fetched, "error": text}
    return answers


def _board_breakdown(answers: list, sources: list) -> dict:
    """ScrapeLog.source_breakdown before the filters: one entry per board, never per term (the
    keys are read as board names, also by telemetry).

    `returned` is the unfiltered row count, the only truthful answer to "did this board deliver
    anything at all?": `seen` counts what survived the filters, and `filtered` only rejected rows
    that were new enough to store. It is left off when there is no evidence: a board that was not
    asked, and a frame without a `site` column (empty_sources() skips an entry without it)."""
    out = {s: {"seen": 0, "new": 0} for s in sources}
    for board, entry in out.items():
        mine = [a.boards[board] for a in answers if board in a.boards]
        bad = [b for b in mine if b["status"] in ("failed", "cooldown")]
        if bad:
            entry["error"] = bad[0]["error"] + (
                f" ({len(bad)} of {len(mine)} queries)" if len(bad) < len(mine) else "")
    for a in answers:
        counts = _site_counts(a.frame)
        if a.frame is not None and not a.frame.empty and not counts:
            continue
        asked = [b for b, r in a.boards.items() if r["status"] not in ("cooldown", "skipped")]
        for board in dict.fromkeys(asked + list(counts)):
            entry = out.setdefault(board, {"seen": 0, "new": 0})
            entry["returned"] = entry.get("returned", 0) + counts.get(board, 0)
    return out


# ── What to keep ─────────────────────────────────────────────────────────────

def _ext_id(row) -> str:
    return make_external_id(_clean(row.get("company")) or "", _clean(row.get("title")) or "",
                            _clean(row.get("job_url")) or "")


def _site(row) -> str:
    return str(row.get("site", "")).lower()


@dataclass
class Merged:
    """The postings of all queries, each once. `ids` runs parallel to the frame's rows;
    `matches` names every (query number, row) that returned a posting, first one first."""
    frame: object
    ids: list
    matches: dict
    fetched: int


def merge_answers(answers: list) -> Merged:
    import pandas as pd
    parts = [(i, a.frame) for i, a in enumerate(answers) if a.frame is not None and not a.frame.empty]
    if not parts:
        return Merged(None, [], {}, 0)
    if len(parts) == 1:
        frame = parts[0][1].reset_index(drop=True)
    else:
        # As objects: a column that is empty in one query must not change type in the other's.
        frame = pd.concat([df.astype(object) for _, df in parts], ignore_index=True)
    origin = [i for i, df in parts for _ in range(len(df))]
    ids, matches, first = [], {}, []
    for (_, row), query in zip(frame.iterrows(), origin):
        ext = _ext_id(row)
        first.append(ext not in matches)
        matches.setdefault(ext, []).append((query, row))
        ids.append(ext)
    if len(answers) > 1:     # a one-query search keeps its frame as the boards returned it
        ids = [e for e, keep in zip(ids, first) if keep]
        frame = frame[first].reset_index(drop=True)
    return Merged(frame, ids, matches, len(origin))


@dataclass
class Rules:
    """The filters of one search with its account's global lists."""
    include: list
    exclude: list
    company_filter: list
    global_companies: set
    search_companies: set
    global_titles: list
    body_phrases: list


def load_rules(db, search) -> Rules:
    from backend.analyzer.h1b_checker import load_exclusion_phrases
    global_companies, search_companies = build_search_exclude_sets(db, search)
    return Rules(
        include=search.title_include_keywords or [],
        exclude=search.title_exclude_keywords or [],
        company_filter=search.company_filter or [],
        global_companies=global_companies, search_companies=search_companies,
        global_titles=[kw for kw in (get_global_title_exclude(db) or []) if str(kw).strip()],
        body_phrases=load_exclusion_phrases(db) or [],
    )


@dataclass
class Verdict:
    """What the filters say about one row. `title_ok`: no title list drops it (a run stores a row
    that fails this as ignored); `search_ok`: it passes the search's own title and company layers;
    `seen_ok`: also the global title list, which is what a run counts as found."""
    title_ok: bool = True
    search_ok: bool = True
    seen_ok: bool = True
    reason: Optional[str] = None
    global_hits: list = field(default_factory=list)
    body_hit: Optional[str] = None
    body_checked: bool = False

    @property
    def kept(self) -> bool:
        return self.reason is None


def body_phrase(description, phrases: list) -> Optional[str]:
    """The body-exclusion phrase in a description, or None."""
    from backend.analyzer.h1b_checker import scan_jd_for_h1b_flags
    hit = scan_jd_for_h1b_flags(description or "", phrases)
    return (hit["matched_phrase"] or "matched") if hit["jd_flag"] else None


def filter_rows(jobs_df, rules: Rules) -> list:
    """One Verdict per row, in row order: the one place where a keyword search filters, for the
    run and for the Test. The layers and the order their reasons are named in: title include,
    title exclude, company filter, company excluded (global, then the search's own), global title
    exclude, body phrase."""
    def hits(keywords, title):
        return [kw for kw in keywords if re.search(r"\b" + re.escape(str(kw)) + r"\b", title, re.IGNORECASE)]

    in_title = set(apply_title_filters(jobs_df, rules.include, rules.exclude)[0].index)
    in_company = set(apply_company_filter(jobs_df, rules.company_filter).index)
    out = []
    for idx, row in jobs_df.iterrows():
        title, company = _clean(row.get("title")) or "", (_clean(row.get("company")) or "").lower()
        global_hits = hits(rules.global_titles, title)
        v = Verdict(title_ok=idx in in_title and not global_hits)
        if idx not in in_title:
            excluded = hits(rules.exclude, title)
            if rules.include and not any(include_hit(kw, title.lower()) for kw in rules.include):
                v.reason = f"No match for: {', '.join(rules.include)}"
            elif excluded:
                v.reason = f"Excluded by: {', '.join(excluded)}"
        if v.reason is None:
            if idx not in in_company:
                v.reason = f"Company filter: {', '.join(rules.company_filter)}"
            elif company in rules.global_companies:
                v.reason = f"Company excluded (global): {company}"
            elif company in rules.search_companies:
                v.reason = f"Company excluded: {company}"
            elif idx not in in_title:
                v.reason = "Filtered"
        v.search_ok = v.reason is None
        if v.search_ok and global_hits:
            v.global_hits = global_hits
            v.reason = f"[Global] Excluded by: {', '.join(global_hits)}"
        v.seen_ok = v.reason is None
        if v.seen_ok and rules.body_phrases:
            text = _clean(row.get("description"))
            v.body_checked = bool(text)
            v.body_hit = body_phrase(text, rules.body_phrases)
            if v.body_hit:
                v.reason = f"Body exclusion: {v.body_hit}"
        out.append(v)
    return out


def pick_new(merged: Merged, verdicts: list, known: set, answers: list, budget: Optional[int]) -> tuple:
    """(the postings to add, how many the budget left out). The queries take turns, each giving
    its next posting, so the first term cannot use up what all of them share. What is left out is
    not stored: the next run finds it again."""
    wanted = {e for e, v in zip(merged.ids, verdicts) if v.kept and e not in known}
    if budget is None or len(wanted) <= budget:
        return wanted, 0
    # By term and type: boards asked in requests of their own (query_plan.in_turn) are one query.
    names = [(a.query.term, a.query.job_type) for a in answers]
    lines = {name: [] for name in names}
    for ext, found in merged.matches.items():
        if ext in wanted:
            for name in dict.fromkeys(names[q] for q, _ in found):
                lines[name].append(ext)
    picked, turns = set(), [iter(line) for line in lines.values()]
    while len(picked) < budget:
        for turn in turns:
            ext = next((e for e in turn if e not in picked), None)
            if ext is not None and len(picked) < budget:
                picked.add(ext)
    return picked, len(wanted) - len(picked)


def _budget(search, plan) -> Optional[int]:
    """The most new jobs a run may add. A limit the user set always binds; without one, only a
    search with several queries has one: results_wanted bounds the others."""
    return search.group_budget or (DEFAULT_GROUP_BUDGET if plan.grouped else None)


def _query_breakdown(plan, answers: list, merged: Merged, new_ids: set, counts: dict,
                     notes: list = ()) -> dict:
    """ScrapeLog.query_breakdown: how the run went, per term, employment type and board. A new
    job counts for the first query and board that returned it, so the entries add up."""
    first = {}
    for ext in new_ids:
        query, row = merged.matches[ext][0]
        first[query, _site(row)] = first.get((query, _site(row)), 0) + 1
    entries = [{"term": a.query.term, "job_type": a.query.type_on(board), "source": board,
                "status": r["status"], "fetched": r["fetched"], "new": first.get((i, board), 0),
                "error": r["error"]}
               for i, a in enumerate(answers) for board, r in a.boards.items()]
    asked = sum(a.asked_for for a in answers for r in a.boards.values()
                if r["status"] not in ("cooldown", "skipped"))
    unique = len(merged.matches)
    totals = {"terms": len(plan.terms), "queries": len(plan.queries), "requested": asked,
              "fetched": merged.fetched, "unique": unique, "new": len(new_ids), "known": 0,
              "duplicate": merged.fetched - unique, "filtered": 0, "over_budget": 0, **counts,
              "failed": sum(1 for e in entries if e["status"] == "failed")}
    asked_for = {(a.query.term, a.query.job_type) for a in answers
                 if any(r["status"] != "skipped" for r in a.boards.values())}
    skipped = sum(1 for q in plan.queries if (q.term, q.job_type) not in asked_for)
    notes = list(plan.notes) + list(notes)
    if skipped:
        notes.append(f"{skipped} of {len(plan.queries)} queries were not asked: the run ended first")
    return {"totals": totals, "queries": entries, "notes": notes}


def _failure(answers: list) -> Optional[str]:
    """The error of a run none of whose queries got an answer, or None."""
    from backend.scraper.orchestrator import source_label
    results = [(b, r) for a in answers for b, r in a.boards.items() if r["status"] != "skipped"]
    if not results or any(r["status"] in ("ok", "empty") or r["fetched"] for _, r in results):
        return None
    if all(r["status"] == "cooldown" for _, r in results):
        return "No board was asked: each one refused an earlier request and is left alone for a while"
    texts = {}
    for board, r in results:
        if r["status"] == "failed":
            texts.setdefault(board, r["error"])
    return "Every query failed: " + ", ".join(f"{source_label(b)}: {t}" for b, t in texts.items())


# ── Run ──────────────────────────────────────────────────────────────────────

def _run_sync(search, proxy_url: str = None, shared=None) -> dict:
    """Execute a JobSpy search and return results dict.

    `shared` (MT-8): the fetches this search shares with other accounts, see fetch_answers. Its
    own trimming, filters, dedup and checks run under the current account."""
    start_time = time.time()
    # One entry per configured board so a failure is visible next to boards that worked;
    # seeded here (not after the call) so failure paths can still say what was asked for.
    breakdown = {}
    control = run_control.current()
    from backend.activity import log_activity
    from backend.job_monitor import sanitize_run_error

    try:
        # Build source list — filter out 'direct' which is Playwright
        sources = [s for s in (search.sources or []) if s != "direct"]
        if not sources:
            return {"jobs_found": 0, "new_jobs": 0, "ignored_jobs": 0,
                    "error": "No JobSpy sources configured", "source_breakdown": {}}
        breakdown = {s: {"seen": 0, "new": 0} for s in sources}

        plan = query_plan.expand(search)
        asking = replace(plan, queries=query_plan.in_turn(plan, _last_queries(search))) if plan.grouped else plan
        requests = plan_requests(search, asking, proxy_url)
        logger.info(f"Running {'shared ' if shared is not None else ''}JobSpy search: {search.name} — "
                    f"{len(plan.queries)} {'query' if len(plan.queries) == 1 else 'queries'}, sources={sources}")
        answers = fetch_answers(requests, shared, control)
        breakdown = _board_breakdown(answers, sources)
        merged = merge_answers(answers)
        control.check()

        result = {"jobs_found": 0, "new_jobs": 0, "ignored_jobs": 0, "error": None,
                  "duration": time.time() - start_time, "source_breakdown": breakdown}
        if control.stopped:
            result["stopped"] = True
        if all(r["status"] == "cooldown" for a in answers for r in a.boards.values()):
            result["not_asked"] = True
        if plan.grouped:
            result["error"] = _failure(answers)
        if merged.frame is None:
            if plan.grouped:
                result["query_breakdown"] = _query_breakdown(plan, answers, merged, set(), {})
            return result

        _store(search, plan, answers, merged, breakdown, result, control, start_time)

        terms = f" over {len(plan.terms)} terms" if len(plan.terms) > 1 else ""
        log_activity("scrape", f"JobSpy search '{search.name}': {result['new_jobs']} new / "
                               f"{result['jobs_found']} found{terms}"
                     + (f" ({result['ignored_jobs']} filtered out)" if result["ignored_jobs"] else "")
                     + (", stopped" if result.get("stopped") else "")
                     + f" in {result['duration']:.1f}s")
        return result

    except run_control.RunAbandoned:
        # Its failure is already reported by whoever gave the run up; it stores nothing.
        logger.info(f"JobSpy search '{search.name}' was given up; nothing stored")
        return {"jobs_found": 0, "new_jobs": 0, "ignored_jobs": 0, "error": "The run was given up",
                "duration": time.time() - start_time, "source_breakdown": breakdown}
    except Exception as e:
        error = sanitize_run_error(str(e)) or type(e).__name__
        logger.error(f"JobSpy search failed for '{search.name}': {error}")
        log_activity("scrape", f"JobSpy search '{search.name}' failed: {error}")

        return {"jobs_found": 0, "new_jobs": 0, "ignored_jobs": 0, "error": error,
                "duration": time.time() - start_time, "source_breakdown": breakdown}


def _new_job(row, search, ext_id: str) -> Job:
    company, title = _clean(row.get("company")) or "", _clean(row.get("title")) or ""
    return Job(
        external_id=ext_id,
        content_hash=make_content_hash(company, title),
        company=company,
        title=title,
        url=_clean(row.get("job_url")) or "",
        source=f"jobspy_{_site(row)}",
        search_id=search.id,
        description=_clean(row.get("description")),
        location=_clean(row.get("location")),
        # Set by _analyse from the board's own remote tag where it has one
        # (_structured_arrangement), else from the JD cascade.
        remote=None,
        status="new",
        seen=False,
        saved=False,
    )


def _analyse(job, row, search, db, company_lookup, phrases, loop) -> None:
    """The row's yearly pay, then the checks every job gets before it is stored."""
    # Extract salary if present in JobSpy results. Only a yearly USD amount (or one with no
    # interval) is stored; hourly/daily/weekly/monthly pay is not a yearly figure, and a
    # "yearly" one under 1000 is not a salary. What the board stated goes into pay_* as it is.
    min_amount, max_amount = row.get("min_amount"), row.get("max_amount")
    if not _jobspy_yearly(row.get("interval"), min_amount, max_amount) or not _in_usd(row, search):
        min_amount = max_amount = None
    for column, amount in (("salary_min", min_amount), ("salary_max", max_amount)):
        if amount and str(amount) != "nan" and getattr(job, column) is None:
            try:
                setattr(job, column, int(float(amount)))
                job.salary_source = "posting"
            except (ValueError, TypeError):
                pass

    # H-1B check + salary extraction inline, using the run's shared loop/lookup/phrases.
    _apply_h1b_inline(job, db, company_lookup=company_lookup, phrases=phrases, loop=loop)
    try:
        from backend.analyzer.salary_extractor import apply_salary_to_job
        from backend.analyzer.work_arrangement import apply_arrangement_to_job
        from backend.analyzer.location import apply_location_to_job
        apply_salary_to_job(job, getattr(job, "_h1b_median", None))
        apply_arrangement_to_job(job, structured=_structured_arrangement(row, _site(row)))
        apply_location_to_job(job)
    except Exception as analysis_err:
        logger.warning(f"Inline salary analysis failed for {job.title}: {analysis_err}")


def _insert(db, job) -> bool:
    try:
        with db.begin_nested():
            db.add(job)
            db.flush()
        return True
    except IntegrityError:
        logger.debug(f"Duplicate external_id for '{job.title}' at {job.company}, skipping")
    except Exception as e:
        logger.warning(f"Insert failed for '{job.title}' at {job.company} ({job.url}): {type(e).__name__}")
    return False


def _returnable(db, search, ext_ids: list) -> set:
    """Of these known postings, the ones another search's filters dropped: note_sightings puts
    them back in the feed when this search keeps them."""
    from sqlalchemy import or_
    out = set()
    for i in range(0, len(ext_ids), 400):
        out.update(e for (e,) in db.query(Job.external_id).filter(
            Job.external_id.in_(ext_ids[i:i + 400]), Job.status == "ignored", Job.ignored_reason == FILTER,
            or_(Job.search_id.is_(None), Job.search_id != search.id)).all())
    return out


def _store(search, plan, answers, merged: Merged, breakdown: dict, result: dict, control, start_time) -> None:
    """Filter the postings, store the new ones and what this run saw, and fill `result`. All
    network work comes first; then one transaction, committed only while the run is still owned."""
    from backend.models.db import build_company_lookup
    from backend.scraper._shared.analysis import prefetch_h1b

    frame, ids = merged.frame, merged.ids
    db = SessionLocal()
    try:
        rules = load_rules(db, search)
        existing_ids = get_existing_external_ids(db)
        verdicts = filter_rows(frame, rules)
        returning = _returnable(db, search, [e for e, v in zip(ids, verdicts)
                                             if v.kept and e in existing_ids])
    finally:
        db.close()

    picked, over_budget = pick_new(merged, verdicts, existing_ids, answers, _budget(search, plan))
    # Per-board `seen` counted after filtering, so sum(seen) == jobs_found.
    jobs_found = sum(v.seen_ok for v in verdicts)
    if "site" in frame.columns:
        for v, site in zip(verdicts, frame["site"]):
            if v.seen_ok:
                breakdown.setdefault(str(site).lower(), {"seen": 0, "new": 0})["seen"] += 1

    # The rows that become feed jobs, as a copy the descriptions can be written into.
    todo = [i for i, (e, v) in enumerate(zip(ids, verdicts)) if v.kept and (e in picked or e in returning)]
    jobs_df = frame.iloc[todo].copy()

    # Hoisted per run (not per job): one event loop, one company lookup, one parsed phrase list —
    # avoids a fresh loop + full company scan + Settings JSON-parse thousands of times per scrape.
    loop = asyncio.new_event_loop()
    db = None
    try:
        # H-1B lookups for the new jobs happen before the rows are written (S2-01).
        # Non-fatal like `_apply_h1b_inline`: without it the jobs keep what the cache has.
        _prefetch = prefetch_h1b([_clean(c) for c in jobs_df["company"]] if "company" in jobs_df.columns else [])
        try:
            loop.run_until_complete(_prefetch)
        except Exception as e:
            _prefetch.close()
            logger.warning(f"JobSpy H-1B prefetch skipped for '{search.name}': {type(e).__name__}")
        control.check()
        # Not from a LinkedIn that has just refused, nor for a run that is to end.
        try:
            filled = 0 if control.ended or cooldown.waiting(["linkedin"]) else _fill_linkedin_descriptions(
                jobs_df, existing_ids - returning, loop, lambda: control.ended)
            if filled:
                logger.info(f"JobSpy: LinkedIn description for {filled} new jobs in '{search.name}'")
        except Exception as e:  # the jobs are stored without one, as before
            logger.warning(f"JobSpy LinkedIn descriptions skipped for '{search.name}': {type(e).__name__}")
        control.check()
        links = {i: _employer_link(row, _clean(row.get("job_url")) or "", loop) for i, row in jobs_df.iterrows()}
        control.check()

        db = SessionLocal()
        company_lookup = build_company_lookup(db)
        new_ids, dropped_by_body = set(), set()
        ignored_jobs = 0
        brought_back = {j.external_id: j for j in db.query(Job).filter(Job.external_id.in_(sorted(returning))).all()
                        } if returning else {}

        def count_new(row):
            breakdown.setdefault(_site(row) or "unknown", {"seen": 0, "new": 0})["new"] += 1

        for i, row in jobs_df.iterrows():
            control.check()
            ext_id = ids[i]
            job = brought_back.get(ext_id)
            if job is not None:
                # Stored without the checks: it gets them before it returns to the feed.
                job.description = job.description or _clean(row.get("description"))
                job.apply_url = job.apply_url or links[i]
                _analyse(job, row, search, db, company_lookup, rules.body_phrases, loop)
                if job.h1b_jd_flag:
                    dropped_by_body.add(ext_id)
                continue
            if ext_id in existing_ids:
                continue     # the same posting twice in one answer
            job = _new_job(row, search, ext_id)
            job.apply_url = links[i]
            _analyse(job, row, search, db, company_lookup, rules.body_phrases, loop)
            if job.h1b_jd_flag:
                _phrase = getattr(job, "_h1b_matched_phrase", None) or "?"
                logger.info(f"Skipping job (body exclusion): {job.title} @ {job.company} — matched phrase: {_phrase!r}")
                dropped_by_body.add(ext_id)
                continue
            if not _insert(db, job):
                continue
            existing_ids.add(ext_id)
            if counts_as_new(job):
                new_ids.add(ext_id)
                count_new(row)

        # Save filtered-out jobs as "ignored" for dedup purposes. They are counted too, since
        # otherwise storing 8 rows could report only "6 seen, +6 new".
        for (_, row), ext_id, verdict in zip(frame.iterrows(), ids, verdicts):
            if verdict.title_ok or ext_id in existing_ids:
                continue
            job = _new_job(row, search, ext_id)
            mark_ignored(job, FILTER)
            if _insert(db, job):
                existing_ids.add(ext_id)
                ignored_jobs += 1
                entry = breakdown.setdefault(_site(row) or "unknown", {"seen": 0, "new": 0})
                entry["filtered"] = entry.get("filtered", 0) + 1

        # What every query saw, for new and known postings alike.
        kept = {e for e, v in zip(ids, verdicts) if v.kept} - dropped_by_body
        try:
            note_sightings(db, [
                Seen(external_id=ext_id, source=f"jobspy_{_site(row)}",
                     query=answers[query].query.term or None, url=_clean(row.get("job_url")),
                     source_job_id=_clean(row.get("id")), facts=_row_facts(row), kept=ext_id in kept)
                for ext_id, found in merged.matches.items() for query, row in found], search)
        except IntegrityError:
            # The search was deleted while it ran. The jobs matter more than where they came from.
            logger.warning(f"JobSpy: where the jobs of '{search.name}' were found could not be stored")
        for (i, row) in jobs_df.iterrows():
            job = brought_back.get(ids[i])
            if job is not None and job.status == "new" and ids[i] not in new_ids:
                new_ids.add(ids[i])
                count_new(row)

        result.update(jobs_found=jobs_found, new_jobs=len(new_ids), ignored_jobs=ignored_jobs,
                      duration=time.time() - start_time)
        if plan.grouped or over_budget:
            wanted = len(kept)
            result["query_breakdown"] = _query_breakdown(
                plan, answers, merged, new_ids,
                {"filtered": len(set(ids)) - wanted, "over_budget": over_budget,
                 "known": wanted - over_budget - len(new_ids)},
                [f"{over_budget} new postings were left for the next run: the limit is "
                 f"{_budget(search, plan)} new jobs a run"] if over_budget else [])

        row = db.query(Search).filter(Search.id == search.id).first()
        if row:
            row.last_run_at = datetime.now(timezone.utc)
        if control.stopped:     # while the descriptions were read, the longest part of many runs
            result["stopped"] = True
        with control.committing(result):
            db.commit()
    finally:
        loop.close()
        if db is not None:
            db.close()


async def run(search, proxy_url: str = None, shared=None) -> dict:
    """Async entry point — offloads the synchronous JobSpy call to a thread (the account
    context travels with it: to_thread copies the contextvars)."""
    if shared is None:
        return await asyncio.to_thread(_run_sync, search, proxy_url)
    return await asyncio.to_thread(_run_sync, search, proxy_url, shared)


# ── Test ─────────────────────────────────────────────────────────────────────

def _pay_text(row) -> Optional[str]:
    """"$90,000 – $120,000"; an amount in another stated currency names it instead of the $."""
    stated = _clean(row.get("currency"))
    code = normalize_currency(stated) if stated else None
    sign = f"{code} " if code and code != "USD" else "$"
    low, high = _clean(row.get("min_amount")), _clean(row.get("max_amount"))
    try:
        if not low or not float(low):
            return None
        return f"{sign}{int(float(low)):,}" + (f" – {sign}{int(float(high)):,}" if high and float(high) else "")
    except (ValueError, TypeError):
        return None


async def preview(search, db) -> dict:
    """The Test: the run's own queries and filters, and nothing stored but a board's refusal.

    A search with several queries asks for fewer results each (`preview_note` says so) and adds
    `query_breakdown` and, per job, `matched_queries`. A ValueError is a configuration problem
    whose text is for the user."""
    from backend.accounts.settings import get_setting
    plan = query_plan.expand(search)
    proxy_url = get_setting(db, "proxy_url") or None
    requests = plan_requests(search, plan, proxy_url, PREVIEW_RESULTS_PER_QUERY if plan.grouped else None)
    name, first = search.name, requests[0].kwargs
    config = {
        "sources": [s for s in (search.sources or []) if s != "direct"],
        "search_term": first["search_term"],
        "location": first["location"],
        "results_wanted": first["results_wanted"],
        "hours_old": first["hours_old"],
        "job_type": first["job_type"],
        "is_remote": search.is_remote,
        "proxy": bool(proxy_url),
    }
    if plan.grouped:
        config.update(search_terms=plan.terms, job_types=plan.job_types)
    db.rollback()    # no transaction stays open while the boards are asked

    start = time.time()
    control = run_control.RunControl(PREVIEW_SECONDS if plan.grouped else None)
    try:
        answers = await asyncio.to_thread(fetch_answers, requests, None, control)
    except asyncio.CancelledError:
        control.stop()
        raise
    except Exception as e:
        logger.error(f"JobSpy scrape_jobs failed during a Test of '{name}': {type(e).__name__}")
        return {"search_name": name, "error": "Scrape failed; see server logs for details.", "config": config}

    duration = round(time.time() - start, 1)
    merged = merge_answers(answers)
    # {board: text} for each board that failed; source_breakdown keeps its shape.
    source_errors = {b: e["error"] for b, e in _board_breakdown(answers, config["sources"]).items() if "error" in e}
    out = _describe(search, db, plan, answers, merged)
    out = {"search_name": name, "duration": duration, **out, "source_errors": source_errors, "config": config}
    if plan.grouped:
        if error := _failure(answers):
            out["error"] = error
        out["preview_note"] = (f"A Test of several terms asks each board for at most "
                               f"{first['results_wanted']} results per term")
    return out


def _describe(search, db, plan, answers, merged: Merged) -> dict:
    """The Test's result fields: every posting with the filters' verdict on it."""
    frame = merged.frame
    empty = frame is None
    rules = None if empty else load_rules(db, search)
    verdicts = [] if empty else filter_rows(frame, rules)
    jobs = []
    for (_, row), ext_id, v in zip([] if empty else frame.iterrows(), merged.ids, verdicts):
        desc = _clean(row.get("description")) or ""
        has_desc = len(desc) > 50
        jobs.append({
            "title": _clean(row.get("title")) or "",
            "company": _clean(row.get("company")) or "",
            "url": _clean(row.get("job_url")) or "",
            "source": _clean(row.get("site")) or "",
            "location": _clean(row.get("location")) or "",
            "salary": _pay_text(row),
            "has_description": has_desc,
            "desc_length": len(desc) if has_desc else 0,
            "kept": v.kept,
            "reason": v.reason,
            # The global title-exclude keywords that matched, or [].
            "global_excluded_by": v.global_hits,
            # The phrase that would keep the run from storing this row, or null;
            # body_checked is false when there was no description to scan.
            "body_excluded_by": v.body_hit,
            "body_checked": bool(rules.body_phrases) and (v.body_checked or not v.seen_ok),
        })
        if plan.grouped:
            jobs[-1]["matched_queries"] = list(dict.fromkeys(
                answers[q].query.term for q, _ in merged.matches[ext_id]))
    body_hits = sum(1 for v in verdicts if v.body_hit)
    out = {
        "raw_count": len(verdicts),
        "after_filter": sum(v.kept for v in verdicts),
        # Footer arithmetic: how many survived this search's own filters, and how
        # many of those the global list then removed.
        "after_search_filter": sum(v.search_ok for v in verdicts),
        "global_excluded_count": sum(1 for v in verdicts if v.global_hits),
        "global_exclude_keyword_count": len(rules.global_titles) if rules else 0,
        # Footer arithmetic: kept · title/company-filtered · would-be-ignored
        "body_excluded_count": body_hits,
        "body_unchecked_count": sum(1 for v in verdicts if v.seen_ok and not v.body_checked) if rules and rules.body_phrases else 0,
        "body_phrase_count": len(rules.body_phrases) if rules else 0,
        "source_breakdown": {} if empty or "site" not in frame.columns else frame["site"].value_counts().to_dict(),
        "company_breakdown": ({} if empty or "company" not in frame.columns
                              else frame["company"].value_counts().head(20).to_dict()),
        "include_keywords": search.title_include_keywords or [],
        "exclude_keywords": search.title_exclude_keywords or [],
        "company_filter": search.company_filter or [],
        "company_exclude": (list(rules.global_companies | rules.search_companies) if rules
                            else search.company_exclude or []),
        "jobs": jobs,
    }
    if _budget(search, plan) is not None:
        known = get_existing_external_ids(db)
        kept = {e for e, v in zip(merged.ids, verdicts) if v.kept}
        new, over_budget = pick_new(merged, verdicts, known, answers, _budget(search, plan))
        if plan.grouped or over_budget:
            out["query_breakdown"] = _query_breakdown(
                plan, answers, merged, new,
                {"filtered": len(set(merged.ids)) - len(kept), "over_budget": over_budget, "known": len(kept & known)})
    return out
