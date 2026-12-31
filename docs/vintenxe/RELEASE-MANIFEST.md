# Release manifest (candidate, unpublished)

No image, tag or release was published. Digest fields are filled by whoever builds.

| Item | Value |
|---|---|
| Name | `3.1-vx.1` (proposed) |
| Source | `Vintenxe/JobNavigator`, the commit named in `RELEASE-REPORT.md` |
| Based on | `vesaias/JobNavigator` at `2754a8572f6ac991580a1a237645566d1b1bf085`, MIT license, notices kept |
| App version / schema revision | `3.1` / `2` |
| Database | PostgreSQL 16; additive changes only |

## Components

| Image | Built from | Changed by this work | Built here | Digest |
|---|---|---|---|---|
| backend | `Dockerfile.backend` | code only; Dockerfile and `requirements.txt` as upstream | no: Debian mirrors not reachable | `<fill in>` |
| frontend | `Dockerfile.frontend` | code only; `package.json` as upstream | yes, not kept | `<fill in>` |
| runner-manager | `Dockerfile.runner-manager` | no | yes, not kept | `<fill in>` |
| codex, claude, antigravity runners | `Dockerfile.runner` | no | no | `<fill in>` |

The frontend has no lock file, as upstream: two builds may take different patch versions. Record the
digest of the image that was tested and deploy that one.

## Database changes

New tables: `job_sightings`, `source_cooldowns`, `resume_versions`. New nullable columns: see
`REQUIRED_COLUMN_STATEMENTS` in `backend/seed.py`. One-time passes on the first start: who found each stored
job, and the facts in its text. Nothing is dropped or rewritten.

## Configuration

**Required: nothing.** Every new setting has a default, and no environment variable became mandatory.

| Optional | Purpose |
|---|---|
| `<NAME>_FILE` for the names listed in `.env.example` | read a secret from a mounted file |
| `USAJOBS_API_KEY`, `USAJOBS_EMAIL` (or Settings › USAJOBS) | the USAJOBS source; off without them |
| Settings › Scoring | send the scoring profile or not, length of the posting text, one or every résumé in a Full run, jobs per automatic pass |
| Settings › Copies of a posting | what to do with another requisition number |
| `JN_TEST_PG_URL` | tests only, never on a real server |

Secrets to rotate: none because of this change. Decide with r3 whether the install password in the session
cookie is acceptable behind your proxy.
