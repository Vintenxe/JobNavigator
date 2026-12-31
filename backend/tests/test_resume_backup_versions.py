"""Résumé backup (export, import) and versions (snapshot, restore), over the API."""
import copy
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from backend import resume_versions
from backend.accounts.context import use_account
from backend.api import routes_resumes as rr
from backend.models.db import Account, Job, Persona, Resume, ResumeVersion
from backend.tests.r4_support import client, make_job  # noqa: F401
from backend.tests.test_resume_document import CERTS, SECRET, document

LAYOUT_KEYS = ("section_layout", "custom_sections")


def clean(doc=None):
    return {k: v for k, v in (doc or document()).items() if k != "_score"}


def add(db, data=None, **over):
    row = Resume(id=uuid.uuid4(), **{"name": "Base", "is_base": True, "template": "inter", "page_format": "letter",
                                     "json_data": document() if data is None else data, **over})
    db.add(row)
    db.commit()
    return row


def member(db):
    b = Account(name="Partner", role="member")
    db.add(b)
    db.commit()
    return b.id


def send(client, doc, dry_run=False, status=200):
    r = client.post("/api/resumes/import", json={"document": doc, "dry_run": dry_run})
    assert r.status_code == status, r.text
    return r.json()


def one(**row):
    return {"format": "jobnavigator-resumes", "version": 1,
            "resumes": [{"id": "a", "name": "One", "is_base": True, "template": "inter", "json_data": {"summary": "S"}, **row}]}


# ── storing a layout ─────────────────────────────────────────────────────────

def test_a_layout_survives_create_reload_patch_and_copy(client, test_db):
    created = client.post("/api/resumes", json={"name": "B", "json_data": document()}).json()
    assert client.get(f"/api/resumes/{created['id']}").json()["json_data"] == document()
    data = document()
    data["section_layout"].reverse()
    assert client.patch(f"/api/resumes/{created['id']}", json={"json_data": data}).json()["json_data"] == data
    job = make_job(test_db)
    made = client.post("/api/resumes/copy", json={"base_resume_id": created["id"], "job_id": str(job.id)}).json()["json_data"]
    assert [made[k] for k in LAYOUT_KEYS] == [data[k] for k in LAYOUT_KEYS]
    assert "_score" not in made and "SUGGESTED" not in json.dumps(made)
    assert client.get(f"/api/resumes/{created['id']}").json()["json_data"] == data


@pytest.mark.parametrize("method,url", [("post", "/api/resumes"), ("patch", "/api/resumes/{id}"), ("patch", "/api/persona")])
def test_a_malformed_layout_is_refused_and_nothing_is_stored(client, test_db, method, url):
    row = add(test_db)
    bad = {"section_layout": [{"id": "skills"}, {"id": "skills"}], "custom_sections": [{"id": CERTS, "items": "x"}]}
    body = {"resume_content": bad} if "persona" in url else {"name": "X", "json_data": bad}
    r = getattr(client, method)(url.format(id=row.id), json=body)
    assert r.status_code == 400
    assert "skills is listed twice" in r.json()["detail"] and "items must be a list" in r.json()["detail"]
    test_db.expire_all()
    assert [r.json_data for r in test_db.query(Resume)] == [document()]


def test_items_without_an_id_get_one(client):
    data = {"custom_sections": [{"title": "Awards", "items": [{"type": "text", "text": "x"}]}]}
    got = client.post("/api/resumes", json={"name": "B", "json_data": data}).json()["json_data"]["custom_sections"][0]
    assert got["id"].startswith("custom:") and got["items"][0]["id"]


# ── hidden content and the other readers ─────────────────────────────────────

def test_persona_import_carries_the_layout(client, test_db):
    row = add(test_db)
    assert client.post("/api/persona/import", json={"resume_id": str(row.id)}).status_code == 200
    test_db.expire_all()
    content = test_db.query(Persona).one().resume_content
    assert [content[k] for k in LAYOUT_KEYS] == [document()[k] for k in LAYOUT_KEYS]
    legacy = add(test_db, {"summary": "S"})
    client.post("/api/persona/import", json={"resume_id": str(legacy.id)})
    test_db.expire_all()
    assert not set(LAYOUT_KEYS) & set(test_db.query(Persona).one().resume_content)


def test_autofill_letters_and_interview_prep_see_visible_content_only(client, test_db):
    from backend.analyzer.cover_letter_generator import build_cover_letter_prompt
    from backend.api.routes_autofill import _flatten_persona
    from backend.models.db import Application
    persona = Persona(id=1, contact={"first_name": "Dana"}, resume_content=document())
    job = make_job(test_db)
    add(test_db, is_base=False, job_id=job.id)
    application = Application(id=uuid.uuid4(), job_id=job.id, status="applied")
    test_db.add_all([persona, application])
    test_db.commit()
    texts = {"autofill": _flatten_persona(persona),
             "letter": build_cover_letter_prompt(document(), {}, "JD", "v", "standard", "{job_description}")[0]}
    reply = client.get(f"/api/applications/{application.id}/prep")
    assert reply.status_code == 200, reply.text
    texts["prep"] = reply.json()["text"]
    for name, text in texts.items():
        assert "Cloud Practitioner" in text, name
        for secret in ("HIDDEN", "SUGGESTED", "University of Porto"):
            assert secret not in text, (name, secret)


# ── versions ─────────────────────────────────────────────────────────────────

def test_a_review_keeps_the_text_it_replaces_and_a_restore_can_be_undone(client, test_db):
    row = add(test_db, {"summary": "one"}, template="inter")
    url = f"/api/resumes/{row.id}"
    assert client.get(f"{url}/versions").json() == []
    client.patch(url, json={"json_data": {"summary": "two"}})                  # an ordinary save keeps none
    assert client.get(f"{url}/versions").json() == []
    client.patch(url, json={"json_data": {"summary": "three"}, "template": "modern", "snapshot": True})
    (version,) = client.get(f"{url}/versions").json()
    assert version["reason"] == "review" and version["template"] == "inter" and version["created_at"]
    assert "json_data" not in version

    restored = client.post(f"{url}/versions/{version['id']}/restore").json()
    assert restored["json_data"] == {"summary": "two"} and restored["template"] == "inter"
    newest, _ = client.get(f"{url}/versions").json()
    assert newest["reason"] == "restore"
    undone = client.post(f"{url}/versions/{newest['id']}/restore").json()
    assert undone["json_data"] == {"summary": "three"} and undone["template"] == "modern"


@pytest.mark.parametrize("extra", [{"snapshot": "yes"}, {"snapshot": True, "reason": ""}, {"snapshot": True, "reason": "x" * 41},
                                   {"snapshot": True, "reason": 5}])
def test_a_bad_snapshot_request_changes_nothing(client, test_db, extra):
    row = add(test_db, {"summary": "one"})
    assert client.patch(f"/api/resumes/{row.id}", json={"json_data": {"summary": "two"}, **extra}).status_code == 400
    test_db.expire_all()
    assert test_db.get(Resume, row.id).json_data == {"summary": "one"} and test_db.query(ResumeVersion).count() == 0


def test_versions_are_capped_and_equal_states_are_stored_once(client, test_db):
    row = add(test_db, {"summary": "0"})
    other = add(test_db, {"summary": "other"})
    resume_versions.snapshot(test_db, other, "edit")
    start = datetime.now(timezone.utc) - timedelta(hours=1)
    for n in range(25):
        row.json_data = {"summary": str(n)}
        v = resume_versions.snapshot(test_db, row, "edit")
        assert resume_versions.snapshot(test_db, row, "edit") is v
        v.created_at = start + timedelta(seconds=n)
        test_db.commit()
    kept = [v.json_data["summary"] for v in test_db.query(ResumeVersion).filter(ResumeVersion.resume_id == row.id)
            .order_by(ResumeVersion.created_at)]
    assert kept == [str(n) for n in range(5, 25)]
    assert test_db.query(ResumeVersion).filter(ResumeVersion.resume_id == other.id).count() == 1
    # The oldest one can still be restored although taking a snapshot drops it.
    oldest = client.get(f"/api/resumes/{row.id}/versions").json()[-1]
    row.json_data = {"summary": "now"}
    test_db.commit()
    assert client.post(f"/api/resumes/{row.id}/versions/{oldest['id']}/restore").json()["json_data"] == {"summary": "5"}
    assert len(client.get(f"/api/resumes/{row.id}/versions").json()) == 20


def test_a_version_whose_template_is_gone_keeps_the_present_one(client, test_db):
    row = add(test_db, {"summary": "one"}, template="modern")
    v = ResumeVersion(resume_id=row.id, reason="edit", template="removed_template", page_format=None, json_data={"summary": "old"})
    test_db.add(v)
    test_db.commit()
    got = client.post(f"/api/resumes/{row.id}/versions/{v.id}/restore").json()
    assert got["template"] == "modern" and got["page_format"] == "letter" and got["json_data"] == {"summary": "old"}


def test_versions_go_with_their_resume_and_belong_to_it(client, test_db):
    row, other = add(test_db, {"summary": "a"}), add(test_db, {"summary": "b"})
    v = resume_versions.snapshot(test_db, row, "edit")
    test_db.commit()
    vid = str(v.id)
    assert client.post(f"/api/resumes/{other.id}/versions/{vid}/restore").status_code == 404
    assert client.post(f"/api/resumes/{row.id}/versions/nope/restore").status_code == 404
    assert client.delete(f"/api/resumes/{row.id}").status_code == 200
    test_db.expire_all()
    assert test_db.query(ResumeVersion).count() == 0


# ── export ───────────────────────────────────────────────────────────────────

def test_a_backup_round_trip_loses_nothing(client, test_db):
    job = make_job(test_db)
    base = add(test_db, template="modern", page_format="a4", updated_at=datetime(2026, 1, 2, tzinfo=timezone.utc))
    made = add(test_db, {**document(), "_tailor_notes": "my notes", "_private_cache": 1}, name="Base → Acme", is_base=False,
               parent_id=base.id, job_id=job.id)
    resume_versions.snapshot(test_db, made, "review")
    test_db.commit()
    r = client.get(f"/api/resumes/export?ids={made.id},{base.id}&versions=true")
    assert r.status_code == 200 and 'filename="jobnavigator-resumes-' in r.headers["content-disposition"]
    doc = r.json()
    assert (doc["format"], doc["version"], len(doc["resumes"])) == ("jobnavigator-resumes", 1, 2)
    assert "_score" not in r.text and "_private_cache" not in r.text

    before = {x.id: copy.deepcopy(x.json_data) for x in test_db.query(Resume)}
    preview = send(client, doc, dry_run=True)
    assert preview["ok"] and preview["dry_run"] and preview["created"] == 0 and all(x["id"] is None for x in preview["resumes"])
    assert test_db.query(Resume).count() == 2

    result = send(client, doc)
    assert result["created"] == 2
    test_db.expire_all()
    new_base, new_copy = (test_db.get(Resume, uuid.UUID(x["id"])) for x in result["resumes"])
    assert {new_base.id, new_copy.id}.isdisjoint(before)
    assert new_base.json_data == clean() and new_base.template == "modern" and new_base.page_format == "a4"
    assert new_copy.json_data == {**clean(), "_tailor_notes": "my notes"}
    assert new_copy.parent_id == new_base.id and new_copy.job_id == job.id and new_copy.is_base is False
    assert new_base.updated_at.replace(tzinfo=timezone.utc) == datetime(2026, 1, 2, tzinfo=timezone.utc)
    assert (new_base.name, new_copy.name) == ("Base (imported)", "Base → Acme (imported)")
    assert [v.reason for v in test_db.query(ResumeVersion).filter(ResumeVersion.resume_id == new_copy.id)] == ["review"]
    assert {i: test_db.get(Resume, i).json_data for i in before} == before      # nothing that was there changed
    assert rr._render_html(new_copy.json_data, "inter", "letter") == rr._render_html(made.json_data, "inter", "letter")


def test_export_covers_all_or_the_chosen_ones(client, test_db):
    a, b = add(test_db), add(test_db, name="Other")
    assert len(client.get("/api/resumes/export").json()["resumes"]) == 2
    (row,) = client.get(f"/api/resumes/export?ids={b.id}").json()["resumes"]
    assert row["name"] == "Other" and "versions" not in row
    assert client.get(f"/api/resumes/export?ids={a.id},{uuid.uuid4()}").status_code == 404
    assert client.get("/api/resumes/export?ids=nope").status_code == 422
    assert client.get("/api/resumes/export?ids=,").status_code == 422


def test_a_copy_per_application_still_exports_in_one_file(client, test_db):
    base = add(test_db, {"summary": "x"})
    test_db.add_all([Resume(name=f"c{n}", is_base=False, parent_id=base.id, template="inter", json_data={"summary": "x"})
                     for n in range(1100)])
    test_db.commit()
    r = client.get("/api/resumes/export")
    assert r.status_code == 200, r.text[:200]
    doc = r.json()
    assert len(doc["resumes"]) == 1101
    # a chain of copies as long as the file must not end the import
    for above, row in zip(doc["resumes"], doc["resumes"][1:]):
        row["parent_id"] = above["id"]
    doc["resumes"].reverse()
    assert send(client, doc)["created"] == 1101
    test_db.expire_all()
    assert test_db.query(Resume).filter(Resume.parent_id.is_(None)).count() == 2


def test_an_export_that_could_not_be_imported_is_refused(client, test_db, monkeypatch):
    add(test_db), add(test_db, name="Other")
    monkeypatch.setattr(rr, "BACKUP_MAX_RESUMES", 1)
    r = client.get("/api/resumes/export")
    assert r.status_code == 400 and "Choose them with ids" in r.json()["detail"]
    monkeypatch.setattr(rr, "BACKUP_MAX_RESUMES", 2000)
    monkeypatch.setattr(rr, "BACKUP_MAX_BYTES", 500)
    r = client.get("/api/resumes/export")
    assert r.status_code == 400 and "Choose fewer résumés" in r.json()["detail"]


# ── import ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("doc,message", [
    (None, "not a JobNavigator résumé backup"), ({"format": "other", "version": 1, "resumes": []}, "not a JobNavigator"),
    ({**one(), "version": 2}, "has version 2"), ({**one(), "version": True}, "has version True"),
    ({**one(), "resumes": []}, "holds no résumés"), ({**one(), "resumes": {"a": 1}}, "holds no résumés"),
    ({**one(), "resumes": [{}] * 2001}, "2001 résumés, 2000 at most"),
])
def test_a_file_that_is_not_a_backup_is_refused(client, test_db, doc, message):
    assert message in send(client, doc, status=400)["detail"]
    assert test_db.query(Resume).count() == 0


def test_a_file_that_is_too_large_is_refused(client, monkeypatch):
    monkeypatch.setattr("backend.resume_backup.MAX_BYTES", 200)
    assert "too large" in send(client, one(json_data={"summary": "x" * 300}), status=400)["detail"]


@pytest.mark.parametrize("row,message", [
    ("text", "not a résumé"), ({"name": " "}, "no name"), ({"name": "x", "json_data": []}, "no content"),
    ({"name": "x", "json_data": {}, "is_base": "yes"}, "is_base must be true or false"),
    ({"name": "x", "json_data": {"section_layout": [{"id": "nope"}]}}, "id must be a section name"),
    ({"name": "x", "json_data": {"summary": "x" * 600_000}}, "too large"),
    ({"name": "x", "json_data": {"summary": "a\x00b"}}, "null character"),
    ({"name": "x", "json_data": {"summary": "\ud800"}}, "cannot be stored"),
    ({"name": "x", "json_data": {"summary": float("inf")}}, "a number that cannot be stored"),
    ({"name": "x", "json_data": {"rows": [float("nan")]}}, "a number that cannot be stored"),
])
def test_one_bad_resume_stops_the_import_and_is_named(client, test_db, row, message):
    doc = one()
    doc["resumes"].append(row)
    for dry_run in (True, False):
        r = client.post("/api/resumes/import", content=json.dumps({"document": doc, "dry_run": dry_run}),
                        headers={"content-type": "application/json"})
        assert r.status_code == 200, r.text
        got = r.json()
        assert got["ok"] is False and got["created"] == 0
        assert got["resumes"][0]["errors"] == [] and message in got["resumes"][1]["errors"][0]
    assert test_db.query(Resume).count() == 0


def test_what_this_account_lacks_is_dropped_and_said(client, test_db):
    doc = one(template="garamond_private", page_format="A0", job_id=str(uuid.uuid4()), parent_id=str(uuid.uuid4()),
              json_data={"summary": "S", "_score": {"Tailored": 1}}, versions=[{"json_data": 5}, {"json_data": {"summary": "old"}}])
    (got,) = send(client, doc)["resumes"]
    said = " ".join(got["warnings"])
    for part in ("no template \"garamond_private\"", "Letter is used", "Its job is not in this account", "not in this file",
                 "score", "earlier versions could not be read"):
        assert part in said, part
    row = test_db.get(Resume, uuid.UUID(got["id"]))
    assert row.job_id is None and row.parent_id is None and row.json_data == {"summary": "S"}
    assert row.template in rr.template_paths(rr.TEMPLATES_DIR) and row.page_format == "letter" and got["versions"] == 1


def test_parents_are_found_in_any_order_and_a_circle_is_broken(client, test_db):
    rows = [{"id": i, "name": n, "is_base": False, "template": "inter", "json_data": {}, "parent_id": p}
            for i, n, p in (("c", "Grandchild", "b"), ("b", "Child", "a"), ("a", "Root", None), ("x", "X", "y"), ("y", "Y", "x"), ("z", "Z", "z"))]
    send(client, {**one(), "resumes": rows})
    by_name = {r.name: r for r in test_db.query(Resume)}
    assert by_name["Grandchild"].parent_id == by_name["Child"].id and by_name["Child"].parent_id == by_name["Root"].id
    assert by_name["Z"].parent_id is None
    assert sum(by_name[n].parent_id is not None for n in "XY") == 1


@pytest.mark.parametrize("row", [
    {"name": "a\ud800b"}, {"template": "x\ud800"}, {"page_format": "\ud800"},
    {"versions": [{"json_data": {}, "reason": "a\x00b"}]}, {"versions": [{"json_data": {}, "reason": "a\ud800"}]},
    {"versions": [{"json_data": {"summary": float("inf")}}]}])
def test_text_that_cannot_be_stored_is_cleaned_or_left_out(client, test_db, row):
    for dry_run in (True, False):
        r = client.post("/api/resumes/import", content=json.dumps({"document": one(**row), "dry_run": dry_run}),
                        headers={"content-type": "application/json"})
        assert r.status_code == 200 and r.json()["ok"], r.text
    kept = [test_db.query(Resume).one().name, *(v.reason for v in test_db.query(ResumeVersion))]
    assert not any(c < " " or "\ud800" <= c <= "\udfff" for text in kept for c in text)


def test_a_version_number_that_cannot_be_encoded_is_still_answered(client):
    r = client.post("/api/resumes/import", content=json.dumps({"document": {**one(), "version": "\ud800"}}),
                    headers={"content-type": "application/json"})
    assert r.status_code == 400 and "has version" in r.json()["detail"]


@pytest.mark.parametrize("value,said", [(float("inf"), "number"), ("a\x00b", "null character"), ("\ud800", "text")])
def test_a_resume_the_database_cannot_hold_is_refused(client, test_db, value, said):
    row = add(test_db, {"summary": "S"})
    body = json.dumps({"name": "x", "json_data": {"summary": value}})
    for method, url in (("post", "/api/resumes"), ("patch", f"/api/resumes/{row.id}")):
        r = getattr(client, method)(url, content=body, headers={"content-type": "application/json"})
        assert r.status_code == 400 and said in r.json()["detail"]


def test_names_never_clash(client, test_db):
    add(test_db, name="One")
    doc = one()
    doc["resumes"] *= 2
    assert [r["name"] for r in send(client, doc)["resumes"]] == ["One (imported)", "One (imported) 2"]


def test_a_future_or_unreadable_time_becomes_now(client, test_db):
    (got,) = send(client, one(created_at="2999-01-01T00:00:00+00:00", updated_at="yesterday"))["resumes"]
    row = test_db.get(Resume, uuid.UUID(got["id"]))
    assert row.updated_at.year < 2999 and row.created_at.year < 2999


@pytest.mark.parametrize("bad", ["0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-10:00", "0001-01-01", "1969-12-31T00:00:00Z"])
def test_a_time_outside_any_calendar_becomes_now(client, test_db, bad):
    (got,) = send(client, one(created_at=bad, updated_at=bad, versions=[{"json_data": {}, "created_at": bad}]))["resumes"]
    row, version = test_db.get(Resume, uuid.UUID(got["id"])), test_db.query(ResumeVersion).one()
    now = datetime.now(timezone.utc).year
    assert {row.created_at.year, row.updated_at.year, version.created_at.year} <= {now, now - 1}


# ── accounts ─────────────────────────────────────────────────────────────────

def test_another_accounts_rows_stay_out_of_reach(client, test_db):
    mine = add(test_db)
    b = member(test_db)
    with use_account(b):
        theirs = add(test_db, {"summary": "THEIRS"}, name="Theirs")
        job = Job(id=uuid.uuid4(), title="T", company="C", external_id="b-job")
        test_db.add(job)
        version = resume_versions.snapshot(test_db, theirs, "edit")
        test_db.commit()
        theirs_id, job_id, version_id = str(theirs.id), str(job.id), str(version.id)
    test_db.expunge_all()
    mine_id = str(client.get("/api/resumes").json()[0]["id"])
    assert client.get(f"/api/resumes/export?ids={theirs_id}").status_code == 404
    assert client.get(f"/api/resumes/export?ids={mine_id},{theirs_id}").status_code == 404
    assert "THEIRS" not in client.get("/api/resumes/export?versions=true").text
    assert client.get(f"/api/resumes/{theirs_id}/versions").status_code == 404
    for rid in (mine_id, theirs_id):
        assert client.post(f"/api/resumes/{rid}/versions/{version_id}/restore").status_code == 404
    # A file naming their job and résumé gets the same answer as one naming ids nobody has.
    got = send(client, one(job_id=job_id, parent_id=theirs_id))["resumes"][0]
    nobody = send(client, one(name="Two", job_id=str(uuid.uuid4()), parent_id=str(uuid.uuid4())))["resumes"][0]
    assert got["warnings"] == nobody["warnings"]
    row = test_db.get(Resume, uuid.UUID(got["id"]))
    assert row.job_id is None and row.parent_id is None and row.account_id != b
    with use_account(b):
        assert [r.json_data for r in test_db.query(Resume)] == [{"summary": "THEIRS"}]


def test_a_hidden_section_is_in_the_backup(client, test_db):
    """The backup is the user's own file: it keeps what documents leave out."""
    add(test_db)
    row = client.get("/api/resumes/export").json()["resumes"][0]
    assert {"id": SECRET, "hidden": True} in row["json_data"]["section_layout"] and "HIDDEN-BODY" in json.dumps(row)
