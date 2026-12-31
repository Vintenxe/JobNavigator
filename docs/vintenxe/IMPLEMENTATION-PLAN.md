# Implementation plan and checklist

Durable record of this development effort: what was found, what was decided, who depends on what, and
what is done. The final results, test evidence and deployment runbook are in `RELEASE-REPORT.md` and
`DEPLOYMENT-RUNBOOK.md` next to this file.

- **Repository:** `Vintenxe/JobNavigator` (fork of `vesaias/JobNavigator`)
- **Base commit:** `2754a8572f6ac991580a1a237645566d1b1bf085`, equal to the pinned production baseline
- **Not reconciled:** the locally hardened "r3" deployment. No sanitized artifact of it was supplied, so
  everything here is a **development candidate only** until r3 is compared with it.

## 1. Baseline (before any change)

| Check | Result |
|---|---|
| Backend tests, one process per file | 5,649 passed, 8 failed, 69 skipped, 11 xfailed |
| Frontend tests | 418 passed (35 files) |
| Frontend build, style lint, ruff (CI rule set) | pass |
| Boot twice on PostgreSQL 16 | no failed migration statement |

The 8 failures are not product defects. `test_levels_jobs` (1) needs DNS for levels.fyi, which the
sandbox blocks. `test_run_summary_matches_scrape_log` (4) and `test_test_preview_body_exclusion` (3)
replace `sys.modules["jobspy"]` with a stub and pass only when an earlier test file has already
imported the real package.

## 2. Defects found in the baseline while mapping it

| # | Defect | Where | Handled in |
|---|---|---|---|
| B1 | A multi-résumé Full report can be filed under a résumé that was not in the run | `cv_scorer.score_single_job` | §3 |
| B2 | A Light rescore changes the number and leaves the old Full report shown as current | same | §3 |
| B3 | A job one search's filters dropped is hidden from every other search for good | every ingest | §2 (`sightings.py`) |
| B4 | A search timeout abandons a thread that goes on writing jobs | `jobspy.run` | §1 |
| B5 | A 429 is written on the run and forgotten; the next tick asks again | all sources | §1 (`cooldown.py`) |
| B6 | LCA estimates are shown and filtered as if the posting stated them | JobFeed, `routes_jobs` | §2 |
| B7 | JobSpy pay in another currency is stored as USD | `jobspy.py` | §1/§2 |
| B8 | Four résumé templates, the default included, never print role dates typed in the editor | templates read `dates` | §4 |
| B9 | Tailoring prompts tell the model it "MAY invent" facts, and invented bullets are accepted unless declined | `seed.py`, `ResumeEditor.jsx` | §4 |
| B10 | Tailored bullets merge by position: a reordered reply lands on the wrong employer | `routes_resumes.py` | §4 |
| B11 | Picking a template within 500 ms of typing drops the unsaved edit | `ResumeEditor.jsx` | §4 |
| B12 | Company URLs reach Chromium unchecked (internal hosts, `file://`), and Test returns a screenshot | `routes_companies.py`, `company_pages.py`, `generic.py` | §5 |
| B13 | Several job-system checks match a substring, so any host is fetched (GET and POST) | `phenom`, `talentbrew`, `google`, `oracle_hcm`, `levelsfyi` | §5 |
| B14 | A failed migration is only a log line; startup continues and records success | `seed.py` | done, `verify_schema` |
| B15 | New columns under an unchanged version number are migrated without a backup | `upgrade_backup.py` | done, `SCHEMA_REVISION` |

## 3. Rules every change follows

- Additive, nullable schema only. No `DROP`, no rewrite of stored prompts, rubrics, searches or résumés.
- `NULL` / missing metadata means "as before the upgrade", never a guess.
- Unknown is a state of its own. It is not false, not zero and not a blocker.
- No network call in tests; no paid call without an explicit user action.
- No search term, résumé text, personal fact or raw model output in logs, telemetry or `source_breakdown`.
- Account-owned rows only through scoped queries; every new account-owned table is in the delete and
  export lists (a test enforces it).
- No database session or uncommitted write is held across an `await` that leaves the process.

## 4. Contracts between the parts

### 4.1 Search groups (§1)

- `searches.search_terms`: `null` or `[{"term": str, "enabled": bool}]`; `searches.job_types`: `null` or
  `["fulltime", "contract", "parttime", "internship"]`; `group_budget`: int or null; `category`: str or
  null; `priority`: int or null. Only `keyword` mode uses the first three.
- When `search_terms` is a non-empty list it wins. `search_term` mirrors the first enabled term and
  `job_type` the first job type. A PATCH that sends only `search_term`: equal to the mirror is a no-op;
  different collapses the group to that one literal. The same for `job_type`.
- A legacy `search_term` is one literal query, whatever commas or operators it holds.
- Limits: 25 terms, 200 characters a term, no control characters; case-insensitive duplicates are merged
  (first spelling kept). 422 with a readable message. The parser of typed text (commas and newlines
  separate, `"a, b"` keeps its comma) lives in the browser and has a Python twin for the API; both are
  tested against `backend/tests/fixtures/search_terms.json`.
- `backend/scraper/query_plan.py`: `expand(search) -> Plan` with `queries: [Query(term, job_type,
  sources)]` and `notes` for unsupported combinations. A board that does not take a job-type filter is
  asked once per term, and the plan says its type is unverified. At most 60 queries a run.
- `ScrapeLog.query_breakdown` (null for a one-query run):
  `{"totals": {"terms", "queries", "requested", "fetched", "unique", "new", "known", "duplicate",
  "filtered", "over_budget", "failed"}, "queries": [{"term", "job_type", "source", "status", "fetched",
  "new", "error"}], "notes": [str]}`; `status` is `ok | empty | failed | cooldown | skipped`.
  `source_breakdown` keeps board keys only.
- API: `_search_to_dict` adds the five columns, `last_query_breakdown` and `cooldowns:
  [{source, label, until, reason}]`. `GET /api/searches/source-health` lists all cooldowns.
- Test of a group answers 202 + `run_id` like the other background modes; its result adds
  `query_breakdown` and, per job, `matched_queries: [str]`. A one-query keyword Test stays synchronous.

### 4.2 Provenance and facts (§2)

- `sightings.note_sightings(db, [Seen(...)], search)` once per run before the commit, for new and known
  postings; `Job.ignored_reason = "filter"` on rows a search's own filters drop.
- `job_facts.apply_job_facts(job, facts)` for pay, employment type, dates and requisition number.
- `_job_to_dict` adds: `matched_by: [{source, search_id, search_name, query, first_seen_at,
  last_seen_at, times_seen}]`, `pay: {min, max, currency, period} | null`, `salary_source`,
  `employment_types: [str]`, `posted_at`, `closes_at`, `requisition_id`, `clearance: {level, evidence} |
  null`, `benefits_evidence`, `score_state`, `score_error`, `ats` (`apply_ats`), `possible_copy_of`.
- `score_state`: `unscored | scoring | failed | scored | stale | skipped`.

### 4.3 Scoring (§3)

- Persona node `scoring_profile` (PATCH `/api/persona`, value-checked, all keys optional):
  `clearance {level: none|public_trust|confidential|secret|top_secret|ts_sci|other, status:
  active|current|expired|eligible|unknown, detail, confirmed_on}`, `certifications [{name, status:
  earned|in_progress|planned, date}]`, `employment_types [..]`, `min_compensation`,
  `compensation_currency`, `compensation_period: year|hour`, `hourly_annualization_hours`,
  `benefits_required`, `benefits_notes`, `relocation: nationwide|listed|no`, `relocation_places [..]`,
  `work_arrangements [..]`, `availability`, `objectives`.
- `backend/analyzer/scoring_context.py`: an allowlist, never a dump. Work authorization is sent only
  when the posting's text raises it. Setting `scoring_candidate_context` (default `true`) turns it off.
- `jobs.score_meta`: `{key: {"depth", "report_depth", "scored_at", "resume_name", "resume_hash",
  "context_hash", "posting_hash", "rubric_hash", "schema_hash", "provider", "model", "truncated",
  "validation", "authorization_raised", "run_id"}}`, keyed like `cv_scores`; `jobs.posting_hash` keeps
  the current posting's hash, so finding out-of-date scores reads no texts.
- API: `score_meta: {display name: {..., "stale": [reasons], "report_current": bool}}`. Reasons:
  `resume_changed | context_changed | posting_changed | rubric_changed | resume_deleted`. Nothing is
  rescored on its own.
- A multi-résumé Full run is one call, as before. Its report belongs to that run's best résumé; the
  others are stored as Light. Setting `scoring_full_scope`: `best` (default) or `each` (one call each).
- `requirement_mapping[]` gains `status: met|partial|not_met|unverified`, `classification:
  required|preferred|duty`, `evidence`; `hard_blockers[]` may be a string or `{"text", "evidence",
  "kind"}`. `matched` stays. An old `matched: false` with no `status` reads as "not matched", not as a
  rejection.

### 4.4 Résumé document (§4)

- In `json_data` and `resume_content`, both absent on old records (absent = legacy order, all visible):
  - `section_layout: [{"id": str, "hidden"?: true, "label"?: str}]`; built-in ids are the data keys
    `summary experience skills education projects publications`; custom ids are `custom:<8+ [a-z0-9]>`.
  - `custom_sections: [{"id": "custom:…", "title": str, "items": [{"id": str, "type":
    "text"|"bullets"|"entry", "text"?, "bullets"?: [str], "title"?, "subtitle"?, "date"?, "location"?,
    "description"?}]}]`
- Resolution, the same in `backend/resume_document.py` and `frontend/src/resumeLayout.js`, both tested
  against `backend/tests/fixtures/resume_layout.json`: stored rows in order, unknown and repeated ids
  dropped, then missing built-ins and unlisted custom sections in canonical order. Header is always first.
- A hidden section is left out of preview, PDF, DOCX, scoring, tailoring, letters and autofill.
- `suggested_bullets` are unverified. They are never exported, and accepting one takes the user's own text.
- `GET /api/resumes/export?ids=` and `POST /api/resumes/import {document, dry_run}`; envelope
  `{"format": "jobnavigator-resumes", "version": 1, "resumes": [...]}`.
- `GET /api/resumes/{id}/versions`, `POST /api/resumes/{id}/versions/{version_id}/restore`.

## 5. Order of work and state

- [x] Baseline audit, subsystem maps, this plan
- [x] Foundation: schema, strict migrations, backup on schema change, sightings, facts, cooldown, PG tests
- [x] §1 search groups: backend
- [x] §1 search groups: screen
- [x] §2 facts, provenance, filters: backend
- [x] §2/§3 job feed: screen
- [x] §3 scoring: backend
- [x] §3 scoring profile: screen
- [x] §4 résumé document: backend
- [x] §4 résumé editor: screen
- [x] §5 security findings
- [x] §6 USAJOBS (P1, disabled by default, fixtures only)
- [x] §7 configuration export/import, tracker gaps, cost labels (P1)
- [x] §8 company Test diagnostics (P1)
- [x] Independent review of the whole diff, fixes
- [x] Audit of the brief against code and tests, gaps closed or disclosed in the report
- [x] Demonstration on synthetic data, final suites, report, runbook, draft PR

## 6. Rollback

All new columns are nullable without a server default, and the new tables are read by new code only, so
the previous release runs against the upgraded database (`test_the_previous_release_can_still_write`).
What it does not know, it ignores: a group runs its first enabled term only, section order and custom
sections do not print, and hidden sections **print again**. A rollback after résumés were hidden or
reordered therefore needs a look before anything is exported. Restoring the automatic
`pre_upgrade_…` dump is the full way back and loses what was entered since.

## 7. Test matrix

| Area | How |
|---|---|
| Backend | pytest on SQLite, as CI does |
| Upgrade, constraints, scoping on PostgreSQL | `JN_TEST_PG_URL=… pytest backend/tests/test_pg_*.py` |
| Frontend | Vitest, production build, `tests/tools/stylelint.py` |
| Browser | Playwright against a local backend and PostgreSQL with synthetic data |
| Documents | every template and DOCX rendered, text order and page count read back |
| Security | ruff, pip-audit, npm audit, targeted tests per finding |
