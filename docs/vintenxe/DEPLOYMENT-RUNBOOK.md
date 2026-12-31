# Staging and deployment runbook (proposal, not executed)

**Status: BLOCKED for production.** Nothing in this file has been run against a real environment. Two
things must happen first, and both need the operator:

1. **Reconcile the hardened r3 deployment.** Its changes (image build, digests or signatures, non-root
   user, sandbox, read-only mounts, compose and proxy settings) were not available. This candidate is built
   from upstream `2754a85` and would silently drop whatever r3 added. See section 1.
2. **Approve** the staging run, and after it the change window.

Production keeps running its present images until then. Commands use placeholders in `<…>`; read each before
running it. Nothing here asks for `docker system prune`, a daemon restart, a reboot, or a change to
Infisical, SSO, firewall, certificates or other services.

## 1. Reconcile r3

Give a reviewer, without secrets: the r3 Dockerfiles and compose files, the patch or diff against
`2754a85`, and the image digests. Then, for each r3 change, decide: carry over as it is, adapt, or not
needed, and record it here. Look at these first, because this candidate touches them:

| Area | This candidate | Compare with r3 |
|---|---|---|
| Browser traffic | Scraping Chromium goes through a checking proxy on 127.0.0.1 (`_shared/egress.py`), started in the backend process | If r3 sets `HTTP(S)_PROXY`, Chromium uses that instead and a redirect to an internal host is only refused after it was requested. An egress firewall must allow loopback |
| Chromium sandbox | Unchanged from upstream: not enabled, because the upstream image runs as root | If r3 runs as non-root with the sandbox, keep r3's launch flags. Do not weaken them |
| Startup | Needs rights to `ALTER TABLE`, `CREATE TABLE` and `CREATE INDEX`; stops if a column is missing | A restricted database role must have them for the first start |
| Backup before upgrade | Writes `backups/pre_upgrade_3.1-s1_to_3.1-s2_<time>.sql`; startup stops if that fails | A read-only root needs `backups/` writable, and `pg_dump` 16 or newer in the image |
| Secrets | `<NAME>_FILE` is read for the names in `.env.example` | Can replace environment variables that Infisical injects; optional |
| Access log | Query strings are dropped from the app's own access log | A reverse proxy in front has its own log: check it |

**The code comes from two places.** With the repository's `docker-compose.yml`, `./backend` is mounted over
the code in the backend image, and the images are named `ghcr.io/vesaias/…`, the original project's. So:

- changing an image digest alone neither deploys nor rolls back the backend code; the **checkout** must move too;
- `docker compose pull` fetches the original project's dashboard, without the new screens. Build this
  fork's images under your own names (an override file with `image:` and `JN_RUNNER_IMAGE_PREFIX`), or build
  on the host;
- for a deployment that a digest fully describes, take the `./backend` mount out in the override file, and
  keep a volume for `/root/.linkedin_api`. r3 may have done this already.

Build from a clean checkout of the approved commit, in the operator's own pipeline, and record the
digests. The backend image was **not** built during development (no access to the Debian mirrors); the
frontend and runner-manager images were. GitHub Actions is not active on the fork: enable it, or build
elsewhere, and require a green run of `ci.yml` first.

## 2. Before staging

- [ ] Commit to deploy: `<sha>`; review of the pull request finished; CI green.
- [ ] Present production state written down: the commit of the checkout and whether it has local changes
      (`git rev-parse HEAD`, `git status --short`), whether `./backend` is mounted, image digests (`docker inspect --format '{{.Image}}' <container>`),
      checksums of compose, `.env` and proxy files (`sha256sum`), database version and size, `GET /health`.
- [ ] A backup restored somewhere and counted: a backup nobody restored does not count.
- [ ] Row counts taken for comparison:
      `accounts searches companies jobs applications interviews resumes cover_letters personas settings scrape_log`.

## 3. Staging

A separate host or compose project, its own network **without a route to production**, its own database and
volumes, no production secrets, `JN_SCHEDULER_DISABLED=1`, `JN_TELEMETRY=off`, no Telegram, Gmail or
provider keys. Data: synthetic, or a restored production copy only if the operator approves that in writing;
a restored copy still holds credentials in `settings`, so blank them before the first start.

1. Start with the **baseline** images on the data, note `GET /health`, stop.
2. Start the candidate. Expect in the log the backup line, no `Migration skipped` line, and
   `Read the facts of … stored jobs` once. `GET /health` shows `"schema": {"revision": "2", "status": "ok"}`.
3. Restart twice: no second backup, no second pass, same row counts.
4. Compare the row counts from section 2: equal, except the new tables and `settings`, which gains the new default keys.

### Checklist

| Check | Expect |
|---|---|
| Sign-in, account picker, member PIN, reverse-proxy or SSO headers | as before |
| A member opens another account's job, search, résumé or export by id | 404 |
| Old one-term searches | same text, filters, schedule, active state; Test and Run work |
| A new group with three terms, **Test** first | requests shown before; results by term; nothing stored by Test |
| Board refusal | the card says until when; other boards still searched |
| Stop during a run | ends, keeps what was fetched |
| Old résumés, every template used, PDF and Word | same order and text; role dates now printed |
| Reorder, hide, add a section, download | the file follows; nothing hidden in it |
| Scoring with a **test** key and a spending limit: Light, Full, a changed résumé | report for the right résumé; **Out of date** after the change; no rescore by itself |
| A Persona with contact and demographics filled in | not in the provider's request log |
| Stored custom rubric, schema and tailoring prompts | byte for byte as before |
| USAJOBS with the operator's own key, only if approved | the first-Test list in `USAJOBS.md` |
| Company with an internal address, `file://`, a redirect to an internal host | refused |
| Logs of the whole session | no key, token, `?link=`, résumé text or search term; company page addresses may appear, without their query |
| Scheduler on for one hour, with one harmless search | runs once per interval, no overlap |
| Rollback, section 5 | works on the staging copy |

Stop and report if any row count drops, a migration line fails, or an account sees another's data.

## 4. Change window

Needs explicit approval. Expected interruption: the backup, plus about 22 s per 20,000 stored jobs, plus the
normal start.

1. Pause automatic runs in Settings (note the present values) and wait until nothing runs (Stats › Runs).
2. Take and verify a fresh backup with the established procedure, outside the app as well.
3. Move the checkout to the approved commit (local changes saved first) **and** switch the backend, frontend
   and runner images to the recorded digests, then, for this compose project only:
   `docker compose -p <project> up -d --no-deps <service>`. Leave the database, proxy, volumes and other
   projects alone.
4. Watch the log until `/health` answers with schema `ok`. If the start stops with `MigrationFailed` or
   `Pre-upgrade backup FAILED`, go to section 5: nothing else was started.
5. Row counts, sign-in, one old search Test, one PDF, one page of the feed.
6. Put the schedule back. Watch the first scheduled run and the board cooldowns.
7. After a day: Settings › Résumé & tailoring, look at the prompt notice; Settings › Scoring, decide whether
   the scoring profile may be sent to the provider.

## 5. Rollback

| Situation | Do |
|---|---|
| Startup refused, or a problem in the first hour | Put the previous commit **and** the previous image digests back (section 1: one without the other mixes two versions). The old code runs on the upgraded database: tested with the baseline release (start, read, score data, delete, start the candidate again) |
| Résumés were reordered or hidden meanwhile | Same, but the old code prints hidden sections again and leaves added sections out. Check every résumé before sending one, or restore |
| A search has several terms | The old code asks the first term only |
| Two openings with different requisition numbers | Stay as they are; the old code treats new ones as copies again |
| Data looks wrong | Stop the app, restore the backup of step 2 (or `pre_upgrade_…sql`) into a **new** database, compare, then switch. Anything entered since is lost: export applications first |

Do not drop the new columns or tables: the old code ignores them, and a second upgrade needs them.

## 6. Afterwards

Keep the previous digests and the backup until a full week of scheduled runs, one restore test and one
tailored application went well. Then update this file with what was found.
