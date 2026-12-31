# Release candidate report

**Verdict: development candidate, ready for review and staging. Production readiness: BLOCKED** until the
locally hardened r3 deployment is reconciled (`DEPLOYMENT-RUNBOOK.md`, section 1) and staging has passed.
Nothing here was deployed, merged or released, and no production system, real account, provider key or real
job board was used.

| | |
|---|---|
| Repository | `Vintenxe/JobNavigator`, branch `claude/adoring-brown-1lhhnr`, draft pull request #1 into the fork's `main` |
| Base | `2754a8572f6ac991580a1a237645566d1b1bf085` (the pinned baseline; no newer upstream commit was taken) |
| Code tested | `6bb2115` (later commits on the branch change documents only) |
| Proposed name | `3.1-vx.1`: app version still `3.1`, database schema revision `2` (shown on `/health`) |
| Size | 281 files changed, 36094 insertions(+), 3060 deletions(-); without tests and documents: 157 files, 17915 insertions(+), 2948 deletions(-) |

## 1. What was asked and what is there

| Brief | State | Where to look |
|---|---|---|
| §0 baseline, plan | done | `IMPLEMENTATION-PLAN.md` |
| §1 search groups (P0) | done, but for the clause in section 7 | `query_plan.py`, `jobspy.py`, `TermsEditor.jsx` |
| §2 identity, facts, feed (P0) | done, but for the clauses in section 7; company pages give no dates or job types | `sightings.py`, `job_facts.py`, `posting_facts.py` |
| §3 scoring and profile (P0) | done, but for the clauses in section 7; the optional "upgrade to Full above N" rule was left out, because it spends money on its own and one click does the same | `scoring_context.py`, `score_validate.py`, `score_meta.py` |
| §4 résumé sections, tailoring (P0) | done, but for the clause in section 7; margin and spacing controls were left out: the templates' print layout and its tests fix them, and Word has its own | `resume_document.py`, `tailor_merge.py`, `tailor_claims.py`, `SectionList.jsx` |
| §5 security, migrations (P0) | done for verified findings; Chromium sandbox and session cookie left for r3 | section 4 |
| §6 USAJOBS (P1) | built, **never run against the live API** | `USAJOBS.md` |
| §7 tracker, configuration, efficiency (P1) | partly: see "Not done" in section 7 | `routes_config.py`, `submitted.py` |
| §8 employer monitoring (P1) | Test diagnostics, import and export done; no presets shipped, because no list of employer addresses was verified | `routes_companies.py` |
| §9 deferred work (P2) | not started, see section 7 | |

The brief's **minimum demonstration** is one executable test, `backend/tests/test_demonstration.py`, on
SQLite and PostgreSQL: four typed terms (one a repeat), one board answering 429, two terms returning the same
posting, two openings with different requisition numbers; three jobs stored and scored once each; a second run
adds nothing; an old search with commas asked as one term; a Full report whose requirement statuses (met, unverified, not met) are stored and served as given; a changed résumé marks the score out of date without
a new call; a Word file and a preview in the chosen order without the hidden section or the unverified bullet.
The same path was walked in Chromium on the merged build.

## 2. Test evidence

Run in a Linux container: Python 3.12, Node 22, PostgreSQL 16, Chromium. Outside network blocked.

| Check | Baseline | Candidate |
|---|---|---|
| Backend, one process per file, PostgreSQL and Chromium on | 5,649 passed, 8 failed, 69 skipped, 11 expected failures (PostgreSQL tests did not exist) | **8,589 passed, 0 failed**, 77 skipped, 11 expected failures |
| Backend in CI's order, SQLite only: `pytest backend/tests/` | 5,656 passed, 1 failed (needs DNS) | **8,543 passed, 0 failed**, 123 skipped, 11 expected failures |
| PostgreSQL 16: `JN_TEST_PG_URL=… pytest backend/tests/test_pg_*.py backend/tests/test_demonstration.py` | none | pass, part of the first row |
| Real PDFs, 8 templates × 4 documents: `pytest backend/tests/test_resume_sections_render.py` with a browser | none | 106 passed, order, page count and hidden text read back from the PDF |
| Frontend: `npx vitest run` | 418 passed | **748 passed** |
| Frontend build, `tests/tools/stylelint.py`, `ruff` (CI's rules) | pass | pass |
| Browser suite `tests/e2e`, 33 cases (32 before) | 23 pass, 2 fail, 7 skipped | 25 pass, 1 fail, 7 skipped |
| Upgrade, backup and restore, rollback and forward again, on PostgreSQL | – | done, below |
| `pip-audit` / `npm audit --omit=dev` | 1 known / 0 | the same |

The failing browser case, `mt-flows`, fails two checks on the baseline as well: they need an account that
already has applications. It and `mt-switch` sometimes also stumble at the step that types the owner's PIN, on
the baseline and on the candidate; the cause was not established. Of the 77 skipped tests, 52 need a
running install, 16 Playwright's own browser build (the 8 PDF ones were run separately, with the browser of
this machine), 5 a PostgreSQL `DATABASE_URL` (run separately, pass) and 4 a private dump of the original
maintainer. The seven backend tests
that failed on the baseline when their file ran alone (they left a stub of a library behind) were repaired
without changing what they check.

**Not verified here**

- **CI has not run.** GitHub Actions is not active on the fork. Two jobs were added to it: PostgreSQL, and the
  tests that need a browser; their commands ran here, the jobs themselves did not.
- **The backend image was not built**: the Debian mirrors are not reachable from here. The frontend and
  runner-manager images were built. No Dockerfile and no Python dependency changed.
- No live board, no live USAJOBS, no real model. How well a real model follows the instructions is unknown.
  Code checks the shape, the numbers, the sum, and that a certification in progress or a clearance that is not
  confirmed as active is never stored as met; it cannot judge whether an assessment is fair.
- The pinned Playwright 1.49.1 was used with a newer Chromium than the image ships.
- Firefox was not tested.

### Database

- A dump written by the exact baseline is upgraded in `test_pg_migrations.py`: every row and value of nine
  tables is unchanged, two more starts change nothing, a missing column stops the start.
- The automatic backup before the upgrade ran with the real `pg_dump`, was restored with
  `ON_ERROR_STOP`, and was not repeated on the next starts.
- **Rollback was tried**: the baseline release started on an upgraded database, read, scored data kept,
  deleted a job and a search, and the candidate started on it again.
- 20,000 synthetic jobs: about 22 s once for reading their facts; feed list 0.04 s; "out of date" filter under 1 s.

## 3. Behaviour that changes for existing users

1. New searches exclude no titles. Stored lists stay.
2. A board that answers 429 or 403 is left alone for a while, also by old one-term searches.
3. Two listings with different requisition numbers both stay in the feed (setting: Copies of a posting).
4. A job that one search filtered out can return when another search keeps it. A job **you** ignored does not.
5. Scoring no longer sends the name and contact line. It sends job-relevant Persona answers and the scoring
   profile unless Settings › Scoring turns that off. A résumé with only a header is not scored.
6. A Full reply that breaks the five-category arithmetic is asked for once more, then reported as failed. The
   longest reply went from 2,000 to 4,000 tokens, and a call carries more rules (about 2,800 characters for
   Full, 1,700 for Light) plus the job's facts and the profile.
7. Role dates print in the four templates that dropped them. HTML typed into a résumé or letter prints as text.
8. Tailoring puts back claims the résumé does not support and lists them; suggested bullets are questions.
   Stored prompts are not changed: Settings shows a notice when one invites invention.
9. Addresses that are not public are refused for companies and searches; saved ones fail when used.
10. A copy of a paused search is created paused. Marking a job applied keeps its
    tailored résumé and letter as sent; without a tailored copy you pick the résumé.
11. Startup stops on a half-migrated database.
12. A job is scored automatically when **any** search that kept it says so, not only the first, with that
    search's résumés, while it is at most a week in the feed: an upgrade starts no scoring of old jobs. A limit per pass exists and is off (Settings › Scoring › Jobs per automatic pass).

## 4. Security review

Scope: the findings verified in the baseline and the code of this change. **Not** a complete audit.

| # | Severity | Finding in the baseline | State |
|---|---|---|---|
| W1 | High | Company addresses reached internal hosts and `file://` through Chromium, and Test returned a screenshot | Fixed: checked on save, before and after navigation; browser traffic goes through a local proxy that checks and pins every address |
| W2 | High | A crafted Phenom address sent JSON by POST to any host | Fixed |
| W3 | High | Any address containing TalentBrew's path was fetched | Fixed |
| W4, W6 | Medium | Host checks by substring (levels.fyi, Google, Oracle, Lever, Uber) | Fixed |
| W5, W7 | Medium | Redirects and script navigation not checked again | Fixed, the board clients, Workday, hiring.cafe, Remote Rocketship and the H-1B lookups included |
| W8 | Medium | `javascript:` job links could reach a frame in the app | Fixed at save, at storage and in the screens |
| W9 | Low-medium | Proxy password in the account export | Fixed |
| W10 | Low | Link tokens and the OAuth code in the access log | Fixed; an outer proxy's log is not covered |
| W11 | Low | Unlimited response size | Fixed (50 MB) for every address that can come from outside; clients of fixed hosts (USAJOBS, Apify, Gmail, Telegram) and Chromium pages are not capped |
| New | Medium | `http://10.0.0.1\@example.com/` passed the old check | Fixed |
| W12 | Low | The session cookie holds the install password and is not marked secure | **Open**: upstream design, needs a decision with the reverse proxy |
| W13 | Low | Chromium runs without its sandbox | **Open**: needs a non-root image, r3 |

Checked and found fine: tracer links, login and Gmail redirects, Telegram webhooks, cross-site requests,
cached pages and previews, constant-time comparisons.

Remaining risk: with an operator proxy (`HTTP(S)_PROXY`) a redirect to an internal host is requested by the
browser before it is refused, and the backend must be able to resolve names itself; WebRTC is not proxied.

**Inherited from upstream, for you to judge.** The scraping browser hides the automation flag and names itself
as a normal Chrome, and Workday, hiring.cafe and Remote Rocketship are read with a client that presents
Chrome's TLS fingerprint because the plain one is refused. This work neither added nor extended that. The
brief rules out evading access controls: consider switching those sources off.

Dependencies: `pip-audit` reports `pillow` CVE-2026-137940, no fix available, already excepted in CI and not
reachable here. `npm audit` reports nothing in what is shipped, and 4 in test tools (`vitest`, `jsdom`), as at
the baseline. No SBOM tool was available. No secret, real name, address or key is in the commits; the one
secret-like value in the database fixture was replaced.

## 5. Independent review

Reviewers who had not written the code looked for defects, others tried to refute each claim, a third pass
checked the fixes.

- First pass: 35 findings, 34 reproduced, 1 refuted. 33 fixed, each with a test that fails without the fix.
  One is left as designed: skill rows and bullets that a model leaves out are not put back on their own; the
  review lists them and can restore them.
- Check of the fixes: 19 further defects, all reproduced, 18 fixed; one was a wrong statement about sharing
  between accounts and was corrected.
- Audit of the brief, clause by clause, against code and tests: it found this report too generous. Résumés per
  search, cost per run, a code check on pending certifications, claims in cover letters and the remaining
  HTTP clients were then done; what stays open is in section 7.
- Check of what the audit had added: 8 defects, then 4 more in their fixes, all reproduced and fixed. The worst:
  after an upgrade, overlapping searches would have started paid scoring of old jobs. The rule now was compared
  with the baseline's on 480 generated jobs: nothing older than a week is scored that the baseline would not score.
- The number of defects fell from round to round, but no round found none. Expect a few more in staging.

## 6. What needs a person

| What | Why |
|---|---|
| r3 artifacts without secrets | reconciliation blocks production |
| Enable GitHub Actions on the fork | tests and image builds on every push |
| Approval of the staging run and its data | runbook, section 3 |
| A USAJOBS key of your own | the first Test is the acceptance test |
| Your Persona › Scoring profile | nothing is assumed; until you fill it in, clearance, certifications and pay floor are "not said" |
| Your stored tailoring prompt | Settings shows whether it still invites invention |
| A provider key with a spending limit, in staging | the only way to judge real answers |
| A decision on sources that present themselves as a normal browser | section 4 |

## 7. Known limits and roadmap

**Limits:** JobSpy passes on no Retry-After, so waits are defaults. LinkedIn and Google do not filter by job
type. The tailoring check compares words: it can miss an invention in plain words, and it sometimes puts back
a fair rewording (listed in the review). Copies hidden before this release stay hidden. Copies tailored from
the Persona show left-out claims but no before and after. Saved feed views live in the browser and are cleared
when the account is switched.

**Not done, though the brief names it**

- §1: hybrid as a choice in a search (the boards offer remote or not; the feed filters hybrid).
- §2: feed filters for role type, for blockers or open points, and for "meets" against "straddles" your pay floor.
  Other job systems than Workday and Oracle do not name requisitions, so identical postings there still count
  as copies, listed under the original.
- §3: stopping a scoring pass by hand, and a limit in money. Saved jobs without a score still get a Full score at
  the next scrape, as in the baseline.
- §4: assessing with hidden sections or the whole Persona as an option beside the chosen résumé.
- §7: progress inside a run, review priority and required verification as fields of the tracker (there is a
  free checklist), batch editing beyond pause and resume, a test in Firefox.
- §6, §8: other official sources for cleared jobs could not be researched from here; no employer presets.

**Next, in this order**

1. r3 reconciliation, non-root image with the Chromium sandbox, newer Playwright.
2. Session cookie without the password, `secure` behind HTTPS.
3. USAJOBS after a live test: remaining filters, codes and names.
4. Dates and job types from the job systems of companies (section 8), page-cap notice in the scrape log.
5. Progress inside a running search, stopping a scoring pass, a money limit.
6. Research into official sources for cleared jobs, ClearanceJobs first: is there an API, and on what terms.
7. Qualification and desirability as two scores, designed so that old scores keep their meaning.
8. Credentials at rest: a design with Infisical or file references before any migration.
