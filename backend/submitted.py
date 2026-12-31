"""What was sent with an application, kept as it was: the résumé as a version of its own
(resume_versions, reason "applied") and the cover letter as a copy on the application.

Recorded when the application is logged, or when the user says so later. An application from
before this has neither, and nothing is guessed for it. Nothing here commits.
"""
import copy
from types import SimpleNamespace

from sqlalchemy.orm.attributes import flag_modified

from backend import resume_versions
from backend.analyzer.letter_claims import without_claims
from backend.models.db import Application, CoverLetter, Job, Resume, ResumeVersion, utcnow


def tailored_copy(db, job_id):
    """The job's tailored copy that was changed last, or None."""
    return (db.query(Resume).filter(Resume.job_id == job_id, Resume.is_base == False)  # noqa: E712
            .order_by(Resume.updated_at.desc()).first())


def named_resume(db, name):
    """The one base résumé called `name`; None when there is none, or more than one."""
    if not (name or "").strip():
        return None
    found = db.query(Resume).filter(Resume.name == name, Resume.is_base == True).limit(2).all()  # noqa: E712
    return found[0] if len(found) == 1 else None


def record(db, app: Application, resume=None) -> None:
    """Freeze `resume` and the job's newest letter as what was sent with `app`, replacing what was
    recorded before. With no résumé nothing is recorded for it: which one was sent is unknown."""
    if resume is not None:
        before = app.resume_version_id
        version = resume_versions.snapshot(db, resume, resume_versions.APPLIED)
        app.resume_version_id = version.id
        app.cv_version_used = resume.name
        db.flush()
        if before is not None and before != version.id:
            _drop_unused(db, before)
    letter = (db.query(CoverLetter).filter(CoverLetter.job_id == app.job_id)
              .order_by(CoverLetter.updated_at.desc()).first())
    if letter is not None:
        app.submitted_letter = {
            "name": letter.name, "template": letter.template, "page_format": letter.page_format,
            "json_data": copy.deepcopy(without_claims(letter.json_data)), "at": utcnow().isoformat()}
        flag_modified(app, "submitted_letter")


def delete_application(db, app: Application) -> None:
    """Delete `app` and give its job back to the feed as Saved (it would count as applied for
    ever otherwise). The version it was sent with goes too, unless it is still needed."""
    job, version_id = app.job, app.resume_version_id
    if job is not None and job.status == "applied":
        job.status = "saved"
    db.delete(app)
    db.flush()
    if version_id is not None:
        _drop_unused(db, version_id)


def _drop_unused(db, version_id) -> None:
    """Delete a sent version no application points at any more. One that holds an earlier state of
    a résumé changed since stays, as an ordinary version of it."""
    if db.query(Application.id).filter(Application.resume_version_id == version_id).first():
        return
    version = db.query(ResumeVersion).filter(ResumeVersion.id == version_id).first()
    if version is None:
        return
    resume = db.query(Resume).filter(Resume.id == version.resume_id).first() if version.resume_id else None
    if resume is None or resume_versions.same_state(version, resume):
        db.delete(version)


def keep_after_resume(db, resume_ids) -> int:
    """Before résumés are deleted: detach the versions applications were sent with, so the record
    of what was sent outlives them. Returns how many."""
    sent = [v for (v,) in db.query(Application.resume_version_id)
            .filter(Application.resume_version_id.isnot(None))]
    if not sent:
        return 0
    return (db.query(ResumeVersion)
            .filter(ResumeVersion.resume_id.in_(resume_ids), ResumeVersion.id.in_(sent))
            .update({"resume_id": None}, synchronize_session="fetch"))


def views(db, apps) -> dict:
    """{application id: {"submitted_resume", "submitted_letter"}} for a list, without the content."""
    ids = {a.resume_version_id for a in apps if a.resume_version_id}
    kept = {}
    if ids:
        kept = {v.id: v for v in db.query(ResumeVersion.id, ResumeVersion.resume_id, ResumeVersion.created_at)
                .filter(ResumeVersion.id.in_(ids))}
    out = {}
    for a in apps:
        v = kept.get(a.resume_version_id)
        letter = a.submitted_letter if isinstance(a.submitted_letter, dict) else None
        out[a.id] = {
            "submitted_resume": {"name": a.cv_version_used or "Résumé", "version_id": str(v.id),
                                 "resume_id": str(v.resume_id) if v.resume_id else None,
                                 "at": v.created_at.isoformat() if v.created_at else None} if v else None,
            "submitted_letter": {"name": letter.get("name"), "at": letter.get("at")} if letter else None,
        }
    return out


async def resume_pdf(db, app: Application):
    """(PDF bytes, file name without extension) of the résumé as it was sent, or None. Its links
    are the user's own addresses, not tracked ones: opening the record must not count as a click."""
    from backend.api.routes_resumes import (
        _footer_html_template, _header_name, _render_html, _render_pdf, _tailored_resume_footer_text)
    version = (db.query(ResumeVersion).filter(ResumeVersion.id == app.resume_version_id).first()
               if app.resume_version_id else None)
    if version is None:
        return None
    data = version.json_data or {}
    resume = db.query(Resume).filter(Resume.id == version.resume_id).first() if version.resume_id else None
    job = db.query(Job).filter(Job.id == app.job_id).first()
    footer = ""
    if data.get("footer_enabled") is True:
        footer = _tailored_resume_footer_text(
            SimpleNamespace(is_base=bool(resume and resume.is_base), job_id=app.job_id, json_data=data), job)
    pdf = await _pdf(_render_pdf, _render_html(data, version.template, version.page_format or "letter"),
                     version.page_format, display_header_footer=bool(footer), header_template="<span></span>",
                     footer_template=_footer_html_template(footer))
    return pdf, _file_stem(_header_name(data), job, "Resume")


async def letter_pdf(db, app: Application):
    """(PDF bytes, file name without extension) of the letter as it was sent, or None."""
    from backend.api.routes_cover_letters import _render_html
    from backend.api.routes_resumes import _header_name, _render_pdf
    letter = app.submitted_letter if isinstance(app.submitted_letter, dict) else None
    if letter is None:
        return None
    data = letter.get("json_data") or {}
    pdf = await _pdf(_render_pdf, _render_html(data, letter.get("template"), letter.get("page_format") or "letter"),
                     letter.get("page_format"))
    return pdf, _file_stem(_header_name(data), db.query(Job).filter(Job.id == app.job_id).first(), "CoverLetter")


async def _pdf(render, html: str, page_format, **options) -> bytes:
    return await render(html, format="A4" if (page_format or "").lower() == "a4" else "Letter",
                        print_background=True,
                        margin={"top": "0", "right": "0", "bottom": "0", "left": "0"}, **options)


def _file_stem(person: str, job, what: str) -> str:
    parts = [person or "Application", job.company if job else "", what, "sent"]
    words = ("".join(c for c in (p or "") if c.isalnum() or c in "-_") for p in parts)
    return "_".join(w for w in words if w)
