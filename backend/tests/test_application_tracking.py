"""The tracker: next action and its date, the checklist, what was sent (frozen), and the export."""
import csv
import io
import json
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from backend import resume_versions, submitted
from backend.accounts.context import use_account
from backend.models.db import Account, Application, CoverLetter, Job, Resume, ResumeVersion
from backend.scraper._shared.dedup import make_external_id
from backend.tests.r4_support import client  # noqa: F401 (fixture)

CV = {"header": {"name": "Dana Ortiz", "contact_items": []}, "summary": "As it was sent"}


@pytest.fixture(autouse=True)
def _no_background_work(monkeypatch):
    async def nothing(*a, **k):
        return None
    monkeypatch.setattr("backend.api.routes_applications._cache_job_page", nothing)
    monkeypatch.setattr("backend.api.routes_applications._fetch_and_store_description", nothing)
    monkeypatch.setattr("backend.analyzer.h1b_checker.fetch_h1b_for_company_id", lambda *a, **k: None)


@pytest.fixture
def pdfs(monkeypatch):
    """The HTML and options each PDF was printed from; the "PDF" is the HTML."""
    made = []

    async def fake(html, **options):
        made.append((html, options))
        return html.encode()
    monkeypatch.setattr("backend.api.routes_resumes._render_pdf", fake)
    return made


def _job(db, n=1, **kw):
    kw = {"company": "Acme", "title": f"Engineer {n}", "url": f"https://acme.example/jobs/{n}", "status": "new", **kw}
    job = Job(external_id=make_external_id(kw["company"], kw["title"], kw["url"]), **kw)
    db.add(job)
    db.commit()
    return job


def _resume(db, name="Base", job=None, **kw):
    r = Resume(name=name, is_base=job is None, job_id=job.id if job else None, template="inter",
               page_format="a4", json_data=json.loads(json.dumps({**CV, **kw})))
    db.add(r)
    db.commit()
    return r


def _log(client, n=1, **body):
    return client.post("/api/applications", json={"company": "Acme", "title": f"Engineer {n}",
                                                  "url": f"https://acme.example/jobs/{n}", **body})


def _apps(client):
    return client.get("/api/applications").json()["applications"]


# ── next action, dates, checklist ────────────────────────────────────────────

def test_next_action_is_set_moved_and_cleared(client):
    app = _log(client).json()["id"]
    r = client.patch(f"/api/applications/{app}", json={"next_action": "  Send references ", "next_action_date": "2027-02-01"})
    assert r.status_code == 200
    assert (r.json()["next_action"], r.json()["next_action_date"]) == ("Send references", "2027-02-01")
    assert _apps(client)[0]["next_action_date"] == "2027-02-01"
    assert client.patch(f"/api/applications/{app}", json={"next_action_date": ""}).json()["next_action_date"] is None
    r = client.patch(f"/api/applications/{app}", json={"next_action": None}).json()
    assert r["next_action"] is None


@pytest.mark.parametrize("body", [
    {"next_action_date": "tomorrow"}, {"next_action_date": "2027-02-30"}, {"next_action_date": 20270201},
    {"next_action_date": ["2027-02-01"]}, {"next_action": "x" * 301}, {"next_action": 5}, {"applied_at": "soon"},
    {"checklist": "call"}, {"checklist": [{"text": ""}]}, {"checklist": [{"text": "a", "done": "yes"}]},
    {"checklist": ["a"]}, {"checklist": [{"text": "a"}] * 31}, {"checklist": [{"text": "x" * 201}]},
])
def test_a_bad_value_is_refused_and_nothing_is_saved(client, body):
    app = _log(client).json()["id"]
    r = client.patch(f"/api/applications/{app}", json={"notes": "keep me out", **body})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    assert _apps(client)[0]["notes"] is None


def test_the_checklist_round_trips(client, test_db):
    app = _log(client).json()["id"]
    assert _apps(client)[0]["checklist"] == []
    steps = [{"text": " Portfolio link ", "done": True}, {"text": "Ask Sam for a referral"}]
    r = client.patch(f"/api/applications/{app}", json={"checklist": steps}).json()
    assert r["checklist"] == [{"text": "Portfolio link", "done": True}, {"text": "Ask Sam for a referral", "done": False}]
    assert client.patch(f"/api/applications/{app}", json={"checklist": []}).json()["checklist"] == []


def test_a_patch_answers_with_the_whole_row(client, test_db):
    """The screen merges the answer into its list, so a missing tailored copy hid the link."""
    job = _job(test_db)
    tailored = _resume(test_db, "Base → Acme", job)
    test_db.add(CoverLetter(name="Letter", job_id=job.id, json_data={}))
    test_db.commit()
    app = _log(client).json()["id"]
    r = client.patch(f"/api/applications/{app}", json={"status": "interview"}).json()
    assert r["tailored_resume_id"] == str(tailored.id) and r["has_cover_letter"] is True


def test_the_closing_date_comes_from_the_job(client, test_db):
    job = _job(test_db, closes_at=datetime(2027, 3, 1, tzinfo=timezone.utc), pay_min=60, pay_max=70,
               pay_currency="USD", pay_period="hour", salary_min=130000, salary_source="lca_estimate")
    _log(client)
    row = _apps(client)[0]
    assert row["closes_at"].startswith("2027-03-01") and row["next_action_date"] is None
    assert row["pay"] == {"min": 60, "max": 70, "currency": "USD", "period": "hour"} and row["salary_state"] == "posted"
    job.closes_at = None
    test_db.commit()
    assert _apps(client)[0]["closes_at"] is None


# ── what was sent ────────────────────────────────────────────────────────────

def test_marking_applied_in_the_feed_freezes_the_tailored_copy_and_letter(client, test_db, pdfs):
    job = _job(test_db)
    tailored = _resume(test_db, "Base → Acme", job)
    letter = CoverLetter(name="Acme letter", job_id=job.id, template="inter", json_data={"greeting": "Dear Acme,"})
    test_db.add(letter)
    test_db.commit()
    assert client.patch(f"/api/jobs/{job.id}", json={"status": "applied"}).status_code == 200
    app = _apps(client)[0]
    assert app["submitted_resume"]["name"] == "Base → Acme"
    assert app["submitted_letter"]["name"] == "Acme letter"
    version = test_db.query(ResumeVersion).one()
    assert (str(version.id), version.reason, version.resume_id) == (
        app["submitted_resume"]["version_id"], "applied", tailored.id)

    # Edits after the fact do not reach what was sent.
    client.patch(f"/api/resumes/{tailored.id}", json={"json_data": {**CV, "summary": "Rewritten later"}, "template": "modern"})
    client.patch(f"/api/cover-letters/{letter.id}", json={"json_data": {"greeting": "Dear Other,"}})
    r = client.get(f"/api/applications/{app['id']}/submitted-resume/pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert "attachment" in r.headers["content-disposition"] and "DanaOrtiz_Acme_Resume_sent" in r.headers["content-disposition"]
    assert "As it was sent" in r.text and "Rewritten later" not in r.text and pdfs[-1][1]["format"] == "A4"
    r = client.get(f"/api/applications/{app['id']}/submitted-letter/pdf")
    assert "Dear Acme," in r.text and "Dear Other" not in r.text


def test_which_resume_is_frozen(client, test_db):
    base = _resume(test_db, "Base")
    _resume(test_db, "Twin"), _resume(test_db, "Twin")
    for n, body, name in (
            (1, {}, None),                                                  # nobody said which
            (2, {"cv_version_used": "Base"}, "Base"),                       # an older client names it
            (3, {"cv_version_used": "Twin"}, None),                         # two have that name
            (4, {"cv_version_used": "Gone"}, None),
            (5, {"resume_id": str(base.id)}, "Base"),
            (6, {"resume_id": None, "cv_version_used": "Base"}, None)):     # "it is being tailored now"
        assert _log(client, n, **body).status_code == 200
        row = next(a for a in _apps(client) if a["title"] == f"Engineer {n}")
        assert (row["submitted_resume"] or {}).get("name") == name, n
        assert row["submitted_letter"] is None
    assert _log(client, 7, resume_id=str(uuid.uuid4())).status_code == 404
    assert test_db.query(Application).count() == 6


def test_a_named_resume_wins_over_the_tailored_copy(client, test_db):
    """The caller says what was sent; another résumé must never be recorded in its place."""
    _resume(test_db, "Backend CV", summary="BASE")
    for n, named, sent in ((1, "Backend CV", "Backend CV"), (2, "Copy 2", "Copy 2"), (3, "", "Copy 3"), (4, "Paper CV", None)):
        _resume(test_db, f"Copy {n}", _job(test_db, n), summary="TAILORED")
        assert _log(client, n, cv_version_used=named).status_code == 200
        row = next(a for a in _apps(client) if a["title"] == f"Engineer {n}")
        assert (row["submitted_resume"] or {}).get("name") == sent, n
        assert row["cv_version_used"] == (sent or named)
    kept = {v.json_data["summary"] for v in test_db.query(ResumeVersion)}
    assert kept == {"BASE", "TAILORED"} and test_db.query(ResumeVersion).count() == 3


def test_the_name_of_what_was_sent_stays(client, test_db):
    _resume(test_db, "Backend CV")
    app = _log(client, 1, cv_version_used="Backend CV").json()["id"]
    r = client.patch(f"/api/applications/{app}", json={"cv_version_used": "Data CV", "notes": "n", "status": "interview"})
    assert r.status_code == 409 and "/submitted" in r.json()["detail"]
    row = _apps(client)[0]
    assert (row["submitted_resume"]["name"], row["notes"], row["status"]) == ("Backend CV", None, "applied")
    r = client.patch(f"/api/applications/{app}", json={"cv_version_used": "Backend CV", "notes": "n"})   # sent back unchanged
    assert r.status_code == 200 and r.json()["notes"] == "n"
    bare = _log(client, 2, cv_version_used="Typed").json()["id"]                 # nothing was kept, so the label is free
    assert client.patch(f"/api/applications/{bare}", json={"cv_version_used": "Other"}).json()["cv_version_used"] == "Other"


def test_what_was_sent_can_be_recorded_later(client, test_db, pdfs):
    job = _job(test_db)
    app = _log(client, resume_id=None).json()["id"]
    assert client.get(f"/api/applications/{app}/submitted-resume/pdf").status_code == 404
    assert client.get(f"/api/applications/{app}/submitted-letter/pdf").status_code == 404
    assert client.post(f"/api/applications/{app}/submitted", json={}).status_code == 409   # no tailored copy yet
    _resume(test_db, "Copy", job)
    assert client.post(f"/api/applications/{app}/submitted").json()["submitted_resume"]["name"] == "Copy"
    base = _resume(test_db, "Base")
    r = client.post(f"/api/applications/{app}/submitted", json={"resume_id": str(base.id)}).json()
    assert r["submitted_resume"]["name"] == "Base"
    test_db.expire_all()
    assert [v.resume_id for v in test_db.query(ResumeVersion)] == [base.id]    # the replaced record is gone


def test_existing_applications_are_not_touched(client, test_db):
    job = _job(test_db, status="applied")
    test_db.add(Application(job_id=job.id))
    test_db.commit()
    _resume(test_db, "Copy", job)
    row = _apps(client)[0]
    assert row["submitted_resume"] is None and row["submitted_letter"] is None
    client.patch(f"/api/applications/{row['id']}", json={"status": "interview"})
    assert _apps(client)[0]["submitted_resume"] is None and test_db.query(ResumeVersion).count() == 0


@pytest.mark.parametrize("bulk", [False, True])
def test_undo_removes_the_frozen_version(client, test_db, bulk):
    job = _job(test_db)
    _resume(test_db, "Copy", job)
    made = client.patch(f"/api/jobs/{job.id}", json={"status": "applied"}).json()["created_application_id"]
    assert test_db.query(ResumeVersion).count() == 1
    if bulk:
        assert client.post("/api/applications/bulk-delete", json={"ids": [made]}).json()["deleted"] == 1
    else:
        assert client.delete(f"/api/applications/{made}").status_code == 200
    test_db.expire_all()
    assert test_db.query(ResumeVersion).count() == 0 and test_db.query(Job).one().status == "saved"


def test_undo_keeps_a_state_the_resume_no_longer_has(client, test_db):
    job = _job(test_db)
    copy = _resume(test_db, "Copy", job)
    made = client.patch(f"/api/jobs/{job.id}", json={"status": "applied"}).json()["created_application_id"]
    client.patch(f"/api/resumes/{copy.id}", json={"json_data": {"summary": "changed since"}})
    client.delete(f"/api/applications/{made}")
    assert [v["reason"] for v in client.get(f"/api/resumes/{copy.id}/versions").json()] == ["applied"]


def test_two_applications_with_one_unchanged_resume_share_a_version(client, test_db):
    base = _resume(test_db)
    first, second = (_log(client, n, resume_id=str(base.id)).json()["id"] for n in (1, 2))
    assert test_db.query(ResumeVersion).count() == 1
    client.delete(f"/api/applications/{first}")
    assert _apps(client)[0]["submitted_resume"]["name"] == "Base" and _apps(client)[0]["id"] == second


def test_sent_versions_do_not_count_for_the_cap(client, test_db):
    base = _resume(test_db)
    for n in range(3):
        base.json_data = {"summary": f"sent {n}"}
        test_db.commit()
        _log(client, n, resume_id=str(base.id))
    for n in range(resume_versions.MAX_VERSIONS + 5):
        base.json_data = {"summary": f"edit {n}"}
        resume_versions.snapshot(test_db, base, "review")
        test_db.commit()
    reasons = [v.reason for v in test_db.query(ResumeVersion)]
    assert reasons.count("applied") == 3 and reasons.count("review") == resume_versions.MAX_VERSIONS
    assert all(a["submitted_resume"] for a in _apps(client))


def test_a_later_snapshot_does_not_lean_on_a_sent_version_that_may_go(client, test_db):
    """`review` of an unchanged résumé may reuse the sent version; undoing the application then
    keeps it as long as the résumé has moved on (test_undo_keeps_...), and drops it otherwise."""
    base = _resume(test_db)
    app = _log(client, resume_id=str(base.id)).json()["id"]
    client.patch(f"/api/resumes/{base.id}", json={"json_data": {"summary": "reviewed"}, "snapshot": True})
    client.delete(f"/api/applications/{app}")
    versions = client.get(f"/api/resumes/{base.id}/versions").json()
    assert len(versions) == 1
    back = client.post(f"/api/resumes/{base.id}/versions/{versions[0]['id']}/restore").json()
    assert back["json_data"]["summary"] == "As it was sent"


def test_deleting_the_resume_keeps_the_record(client, test_db, pdfs):
    base = _resume(test_db)
    job = _job(test_db)
    copy = _resume(test_db, "Copy", job)
    copy.parent_id = base.id
    test_db.commit()
    resume_versions.snapshot(test_db, copy, "review")
    test_db.commit()
    app = _log(client).json()["id"]
    assert client.delete(f"/api/resumes/{base.id}").json()["children_deleted"] == 1
    row = _apps(client)[0]
    assert row["submitted_resume"]["name"] == "Copy" and row["submitted_resume"]["resume_id"] is None
    assert "As it was sent" in client.get(f"/api/applications/{app}/submitted-resume/pdf").text
    test_db.expire_all()
    assert test_db.query(ResumeVersion).count() == 1
    client.delete(f"/api/applications/{app}")
    assert test_db.query(ResumeVersion).count() == 0


def test_the_footer_of_a_sent_copy(client, test_db, pdfs):
    job = _job(test_db)
    _resume(test_db, "Copy", job, footer_enabled=True)
    app = _log(client).json()["id"]
    client.get(f"/api/applications/{app}/submitted-resume/pdf")
    assert "Dana Ortiz - Engineer 1 - Acme" in pdfs[-1][1]["footer_template"]


@pytest.mark.asyncio
async def test_telegram_applied_freezes_too(test_db):
    from backend.notifier.telegram import _handle_callback
    job = _job(test_db)
    _resume(test_db, "Copy", job)
    assert await _handle_callback(f"applied_{job.id}") == "Marked as applied!"
    test_db.expire_all()
    assert test_db.query(Application).one().resume_version_id == test_db.query(ResumeVersion).one().id


def test_another_accounts_resume_cannot_be_recorded(client, test_db):
    member = Account(name="B", role="member")
    test_db.add(member)
    test_db.commit()
    with use_account(member.id):
        theirs = _resume(test_db, "Theirs").id
    assert _log(client, 1, resume_id=str(theirs)).status_code == 404
    app = _log(client, 2).json()["id"]
    assert client.post(f"/api/applications/{app}/submitted", json={"resume_id": str(theirs)}).status_code == 404


# ── export ───────────────────────────────────────────────────────────────────

def _csv(client, query=""):
    r = client.get(f"/api/applications/export?format=csv{query}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "applications-" in r.headers["content-disposition"] and ".csv" in r.headers["content-disposition"]
    return list(csv.DictReader(io.StringIO(r.content.decode("utf-8"))))


def test_csv_export(client, test_db):
    job = _job(test_db, company="José & Co", title='=HYPERLINK("https://evil.example","x")', location="+1 Main, St",
               closes_at=datetime(2027, 3, 1, tzinfo=timezone.utc), pay_min=60, pay_period="hour", pay_currency="CAD")
    _resume(test_db, "@Copy", job)
    client.patch(f"/api/jobs/{job.id}", json={"status": "applied"})
    app = _apps(client)[0]["id"]
    client.patch(f"/api/applications/{app}", json={"notes": "SECRET NOTE", "next_action": "-call", "next_action_date": "2027-02-01"})
    row, = _csv(client)
    assert row["Company"] == "José & Co" and row["Status"] == "applied" and row["Link"] == job.url
    assert row["Title"].startswith("'=HYPERLINK") and row["Location"].startswith("'+1") and row["Resume used"] == "'@Copy"
    assert (row["Next action"], row["Due"], row["Posting closes"]) == ("'-call", "2027-02-01", "2027-03-01")
    assert row["Salary as posted"] == "CAD from 60 an hour"
    assert "Notes" not in row and "SECRET" not in json.dumps(row)
    assert _csv(client, "&include_notes=true")[0]["Notes"] == "SECRET NOTE"


def test_an_estimate_is_not_exported_as_posted_pay(client, test_db):
    _job(test_db, salary_min=100000, salary_max=120000, salary_source="lca_estimate")
    _log(client)
    assert _csv(client)[0]["Salary as posted"] == ""


def test_json_export_and_account_scope(client, test_db):
    member = Account(name="B", role="member")
    test_db.add(member)
    test_db.commit()
    with use_account(member.id):
        theirs = _job(test_db, 9, company="THEIRS")
        test_db.add(Application(job_id=theirs.id))
        test_db.commit()
    _log(client, notes="mine")
    data = client.get("/api/applications/export?format=json").json()
    assert data["format"] == "jobnavigator-applications" and [a["company"] for a in data["applications"]] == ["Acme"]
    assert "notes" not in data["applications"][0]
    assert client.get("/api/applications/export?format=json&include_notes=true").json()["applications"][0]["notes"] == "mine"
    assert client.get("/api/applications/export?format=xlsx").status_code == 422


def test_old_dates_and_empty_export(client):
    assert _csv(client) == []
    app = _log(client).json()["id"]
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    assert client.patch(f"/api/applications/{app}", json={"next_action_date": yesterday}).status_code == 200


def test_views_reads_nothing_for_an_empty_list(test_db):
    assert submitted.views(test_db, []) == {}
