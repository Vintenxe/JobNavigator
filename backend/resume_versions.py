"""Earlier states of a résumé (`resume_versions`), taken before a step that replaces its content.

`snapshot` is called inside the caller's transaction, right before the change, and never commits,
so a change and the state it replaced are saved together or not at all.
"""
import copy

from backend.models.db import Resume, ResumeVersion

MAX_VERSIONS = 20      # per résumé; the oldest go first
REASON_MAX = 40        # resume_versions.reason

# Why a version exists. The screen has a text for each; another reason is shown as it is.
TAILOR, REVIEW, RESTORE, EDIT = "tailor", "review", "restore", "edit"


def _newest_first(db, resume_id):
    return (db.query(ResumeVersion).filter(ResumeVersion.resume_id == resume_id)
            .order_by(ResumeVersion.created_at.desc(), ResumeVersion.id.desc()))


def _state(row) -> tuple:
    return row.template, row.page_format, row.json_data or {}


def snapshot(db, resume: Resume, reason: str, json_data: dict | None = None) -> ResumeVersion:
    """Keep the résumé's stored state (or `json_data`, for a source that is not on the row) as a
    version, and drop the oldest above MAX_VERSIONS. A state equal to the newest version is not
    stored twice. The caller commits."""
    version = ResumeVersion(
        resume_id=resume.id, reason=reason[:REASON_MAX], template=resume.template,
        page_format=resume.page_format,
        json_data=copy.deepcopy(resume.json_data if json_data is None else json_data) or {})
    newest = _newest_first(db, resume.id).first()
    if newest is not None and _state(newest) == _state(version):
        return newest
    db.add(version)
    db.flush()
    for old in _newest_first(db, resume.id).offset(MAX_VERSIONS).all():
        db.delete(old)
    return version


def list_versions(db, resume: Resume) -> list[dict]:
    """The résumé's versions, newest first, without their content."""
    return [{"id": str(v.id), "reason": v.reason, "template": v.template, "page_format": v.page_format,
             "created_at": v.created_at.isoformat() if v.created_at else None}
            for v in _newest_first(db, resume.id)]
