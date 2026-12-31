"""Résumé backup: résumés as one JSON file, and back.

An import only ever creates résumés. It never changes one that is there, whatever ids the file
holds: every résumé gets a new id, a parent inside the file is remapped to its new row, and a link
to a job or a parent this account does not have is dropped and reported. Content comes back as it
was, order, hidden sections, custom sections and unknown keys included.
"""
import copy
import json
import re
from datetime import datetime, timezone
from uuid import uuid4

from backend.accounts.owned import get_owned
from backend.models.db import Job, Resume, ResumeVersion, utcnow
from backend.resume_document import with_ids
from backend.resume_versions import MAX_VERSIONS, REASON_MAX

FORMAT, VERSION = "jobnavigator-resumes", 1
MAX_RESUMES = 2000        # one tailored copy per application adds up; MAX_BYTES bounds the work
MAX_BYTES = 10 * 1024 * 1024
MAX_NAME = 300
PAGE_FORMATS = ("letter", "a4")

# The app's own "_" keys that are the user's to keep: the notes of the last tailor, the posting
# pasted for a copy without a job, and the tailor's open review. A score is not among them: it was
# measured against a job and settings the file does not carry.
KEPT_KEYS = {"_tailor_notes": str, "_tailor_context": dict, "_tailor_review": list}

# Also half of a surrogate pair: neither PostgreSQL nor a JSON reply can hold one.
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff]")


class BackupError(ValueError):
    """The file as a whole cannot be read; the message is for the user."""


def _clean(value) -> str:
    return _CONTROL_RE.sub(" ", str(value))


def _content(json_data) -> dict:
    return {k: v for k, v in (json_data or {}).items()
            if not str(k).startswith("_") or isinstance(v, KEPT_KEYS.get(k, ()))}


# ── Export ───────────────────────────────────────────────────────────────────

def export_document(rows: list[Resume], versions: list[ResumeVersion] = ()) -> dict:
    """The backup file for `rows`, with `versions` (theirs, newest first) when given."""
    by_resume: dict = {}
    for v in versions:
        by_resume.setdefault(v.resume_id, []).append({
            "reason": v.reason, "template": v.template, "page_format": v.page_format,
            "created_at": v.created_at.isoformat() if v.created_at else None,
            "json_data": _content(v.json_data)})
    out = []
    for r in rows:
        row = {"id": str(r.id), "name": r.name, "is_base": bool(r.is_base),
               "parent_id": str(r.parent_id) if r.parent_id else None,
               "job_id": str(r.job_id) if r.job_id else None,
               "template": r.template, "page_format": r.page_format,
               "created_at": r.created_at.isoformat() if r.created_at else None,
               "updated_at": r.updated_at.isoformat() if r.updated_at else None,
               "json_data": _content(r.json_data)}
        if r.id in by_resume:
            row["versions"] = by_resume[r.id]
        out.append(row)
    return {"format": FORMAT, "version": VERSION, "exported_at": utcnow().isoformat(), "resumes": out}


# ── Import ───────────────────────────────────────────────────────────────────

def _rows(document) -> list:
    """The file's résumés, or BackupError when it is not a backup this release can read."""
    if not isinstance(document, dict) or document.get("format") != FORMAT:
        raise BackupError("This is not a JobNavigator résumé backup")
    version = document.get("version")
    if version != VERSION or isinstance(version, bool):
        raise BackupError(f"This backup has version {_clean(version)[:20]}; this release reads version {VERSION}")
    rows = document.get("resumes")
    if not isinstance(rows, list) or not rows:
        raise BackupError("The backup holds no résumés")
    if len(rows) > MAX_RESUMES:
        raise BackupError(f"The backup holds {len(rows)} résumés, {MAX_RESUMES} at most")
    try:
        size = len(json.dumps(document, ensure_ascii=False).encode("utf-8", "surrogatepass"))
    except (ValueError, RecursionError) as error:
        raise BackupError("The backup cannot be read") from error
    if size > MAX_BYTES:
        raise BackupError(f"The backup is too large ({size // 1024 // 1024} MB, max {MAX_BYTES // 1024 // 1024} MB)")
    return rows


def _when(value):
    """A time of the file in UTC, or None when it is missing, unreadable, in the future or before
    1970. An empty date ("0001-01-01") with an offset is a year BC in UTC: PostgreSQL stores it, and
    then no query can read the row."""
    try:
        when = datetime.fromisoformat(value) if isinstance(value, str) else None
        if when is None:
            return None
        when = (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None
    return when if when.year >= 1970 and when <= utcnow() else None


def _parents(rows: list) -> list:
    """The index of each row's parent inside the file, or None. A link that would close a circle
    is None."""
    index = {}
    for n, row in enumerate(rows):
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            index.setdefault(row["id"].lower(), n)
    parents = []
    for row in rows:
        parent = row.get("parent_id") if isinstance(row, dict) else None
        parents.append(index.get(parent.lower()) if isinstance(parent, str) else None)
    for n in range(len(rows)):
        seen, at = {n}, parents[n]
        while at is not None and at not in seen:
            seen.add(at)
            at = parents[at]
        if at == n:
            parents[n] = None
    return parents


def _parents_first(parents: list) -> list[int]:
    order, done = [], set()
    for n in range(len(parents)):
        chain = []
        while n is not None and n not in done:
            done.add(n)
            chain.append(n)
            n = parents[n]
        order += reversed(chain)
    return order


def import_document(db, document, *, templates, default_template: str, check_json, dry_run: bool) -> dict:
    """Read a backup and, unless `dry_run`, create its résumés in one transaction (the caller
    commits). Returns {ok, dry_run, created, resumes: [{index, id, name, is_base, template,
    page_format, sections, versions, warnings, errors}]}. One résumé with an error stops the whole
    import, so a file is never half in. `check_json(value) -> error text or None` is the size and
    shape check every stored résumé passes."""
    rows = _rows(document)
    parents = _parents(rows)
    taken = {name for (name,) in db.query(Resume.name)}
    report, planned = [], []
    for n, row in enumerate(rows):
        entry = {"index": n, "id": None, "name": f"Résumé {n + 1}", "warnings": [], "errors": []}
        report.append(entry)
        if not isinstance(row, dict):
            entry["errors"].append("This entry is not a résumé")
            planned.append(None)
            continue
        planned.append(_plan(db, row, parents[n], entry, taken, templates, default_template, check_json))

    ok = not any(e["errors"] for e in report)
    if ok and not dry_run:
        ids = [uuid4() for _ in rows]
        for n in _parents_first(parents):
            versions = planned[n].pop("versions")
            if parents[n] is not None:
                planned[n]["parent_id"] = ids[parents[n]]
            db.add(Resume(id=ids[n], **planned[n]))
            db.flush()
            db.add_all([ResumeVersion(resume_id=ids[n], **v) for v in versions])
            report[n]["id"] = str(ids[n])
        db.flush()
    return {"ok": ok, "dry_run": dry_run, "created": len(report) if ok and not dry_run else 0, "resumes": report}


def _problem(json_data, check_json) -> str | None:
    if not isinstance(json_data, dict):
        return "The résumé has no content (json_data)"
    return check_json(json_data)


def _plan(db, row: dict, parent_in_file, entry: dict, taken: set, templates, default_template, check_json) -> dict:
    """The Resume columns for one row of the file; what had to change goes to `entry`."""
    warn, errors = entry["warnings"].append, entry["errors"]
    name = row.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append("The résumé has no name")
        name = entry["name"]
    name = _clean(name).strip()[:MAX_NAME] or entry["name"]
    if name in taken:
        base, n = f"{name} (imported)", 2
        name = base
        while name in taken:
            name, n = f"{base} {n}", n + 1
        warn(f"A résumé with this name exists, so this one becomes \"{name}\"")
    taken.add(name)
    is_base = row.get("is_base", True)
    if not isinstance(is_base, bool):
        errors.append("is_base must be true or false")

    template = row.get("template")
    if template not in templates:
        if template:
            warn(f"This install has no template \"{_clean(template)[:60]}\"; {default_template} is used")
        template = default_template
    page_format = row.get("page_format") or "letter"
    if page_format not in PAGE_FORMATS:
        warn("Unknown paper size; Letter is used")
        page_format = "letter"

    json_data = row.get("json_data")
    problem = _problem(json_data, check_json)
    if problem:
        errors.append(problem)
        json_data = {}
    content = _content(json_data)
    if "_score" in json_data:
        warn("Its score was left out: score it again here")

    parent_id = None
    if parent_in_file is None and row.get("parent_id"):
        parent = get_owned(db, Resume, row["parent_id"])
        if parent is not None:
            parent_id = parent.id
        else:
            warn("The résumé it was made from is not in this file, so that link was dropped")
    job_id = None
    if row.get("job_id"):
        job = get_owned(db, Job, row["job_id"])
        if job is not None:
            job_id = job.id
        else:
            warn("Its job is not in this account, so that link was dropped")

    created, updated = _when(row.get("created_at")), _when(row.get("updated_at"))
    versions = _versions(row.get("versions"), templates, check_json, warn)
    entry.update(name=name, is_base=is_base, template=template, page_format=page_format,
                 sections=len(content.get("custom_sections") or []), versions=len(versions))
    return {"name": name, "is_base": is_base, "parent_id": parent_id, "job_id": job_id,
            "template": template, "page_format": page_format, "json_data": copy.deepcopy(with_ids(content)),
            "created_at": created or utcnow(), "updated_at": updated or utcnow(), "versions": versions}


def _versions(value, templates, check_json, warn) -> list[dict]:
    if value is None:
        return []
    out = []
    for v in (value if isinstance(value, list) else [None])[:MAX_VERSIONS]:
        if isinstance(v, dict) and not _problem(v.get("json_data"), check_json):
            out.append({"reason": _clean(v.get("reason") or "import")[:REASON_MAX],
                        "template": v["template"] if v.get("template") in templates else None,
                        "page_format": v["page_format"] if v.get("page_format") in PAGE_FORMATS else None,
                        "json_data": copy.deepcopy(_content(v["json_data"])),
                        "created_at": _when(v.get("created_at")) or utcnow()})
    if not isinstance(value, list) or len(out) < len(value):
        warn("Some of its earlier versions could not be read and were left out")
    return out

