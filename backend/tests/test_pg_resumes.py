"""Résumé versions, backup and layout on a real PostgreSQL: an upgraded database keeps résumés in
JSONB, which loses key order, and checks every foreign key as a row goes in."""
import copy

import pytest

from backend import resume_versions
from backend.accounts.context import use_account
from backend.api import routes_resumes as rr
from backend.models import db as m
from backend.tests.pg_support import needs_pg, pg_fresh, pg_upgraded  # noqa: F401
from backend.tests.test_resume_document import document

pytestmark = needs_pg


@pytest.mark.parametrize("database", ["pg_fresh", "pg_upgraded"])
def test_versions_and_backup(database, request):
    request.getfixturevalue(database)
    db = m.SessionLocal()
    try:
        owner = db.query(m.Account).filter(m.Account.role == "owner").first().id
        with use_account(owner, session=db):
            base = m.Resume(name="PG base", template="inter", json_data=document())
            db.add(base)
            db.flush()
            made = m.Resume(name="PG copy", is_base=False, parent_id=base.id, template="inter", json_data=document())
            db.add(made)
            db.flush()
            resume_versions.snapshot(db, made, "review")
            assert resume_versions.snapshot(db, made, "review").id     # an equal state, read back from JSON or JSONB
            db.commit()
            assert db.query(m.ResumeVersion).filter(m.ResumeVersion.resume_id == made.id).count() == 1

            rows = [{**r, "parent_id": r["parent_id"] and "b", "id": "ab"[r["name"] == "PG base"]}
                    for r in rr.export_document([made, base], db.query(m.ResumeVersion).all())["resumes"]]
            result = rr.import_resumes({"document": {"format": "jobnavigator-resumes", "version": 1, "resumes": rows}}, db=db)
            assert result["ok"] and result["created"] == 2, result
            new = {r.name: r for r in db.query(m.Resume)}
            assert new["PG copy (imported)"].parent_id == new["PG base (imported)"].id
            stored = copy.deepcopy(document())
            del stored["_score"]
            assert new["PG copy (imported)"].json_data == stored
            page = rr._render_html(new["PG copy (imported)"].json_data, "inter", "letter")
            assert page.index("Core skills") < page.index("Northwind Traders") < page.index("Certifications")

            bad = {"format": "jobnavigator-resumes", "version": 1,
                   "resumes": [{"name": "x", "json_data": {"summary": "a\x00b"}}]}
            assert rr.import_resumes({"document": bad}, db=db)["ok"] is False

            rr.delete_resume(str(new["PG copy (imported)"].id), db=db)
            assert db.query(m.ResumeVersion).count() == 1
    finally:
        db.close()


@pytest.mark.parametrize("database", ["pg_fresh", "pg_upgraded"])
def test_what_was_sent_outlives_the_resume(database, request):
    """The foreign keys both ways: a sent version is detached before its résumé goes, and an
    application whose version goes keeps its row."""
    from sqlalchemy import text
    from backend import submitted
    request.getfixturevalue(database)
    db = m.SessionLocal()
    try:
        owner = db.query(m.Account).filter(m.Account.role == "owner").first().id
        with use_account(owner, session=db):
            job = m.Job(external_id="sent-1", company="Acme", title="Dev", url="https://acme.example/1", status="applied")
            db.add(job)
            db.flush()
            made = m.Resume(name="PG sent", is_base=False, job_id=job.id, template="inter", json_data=document())
            app = m.Application(job_id=job.id)
            db.add_all([made, app])
            db.flush()
            submitted.record(db, app, submitted.tailored_copy(db, job.id))
            resume_versions.snapshot(db, made, "review")
            db.commit()
            assert db.execute(text("SELECT submitted_letter IS NULL AND checklist IS NULL FROM applications WHERE id = :i"),
                              {"i": app.id}).scalar() is True      # SQL NULL, not the JSON word
            rr.delete_resume(str(made.id), db=db)
            db.expire_all()
            version = db.query(m.ResumeVersion).filter(m.ResumeVersion.id == app.resume_version_id).one()
            assert version.resume_id is None and version.json_data == document()
            db.query(m.ResumeVersion).filter(m.ResumeVersion.id == version.id).delete()
            db.commit()
            db.expire_all()
            assert app.resume_version_id is None and submitted.views(db, [app])[app.id]["submitted_resume"] is None
            submitted.delete_application(db, app)
            db.commit()
            assert job.status == "saved"
    finally:
        db.close()
