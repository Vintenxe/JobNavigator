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
