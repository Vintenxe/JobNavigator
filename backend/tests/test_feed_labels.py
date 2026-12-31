"""What the screens print about a job must not claim more than is known: an H-1B median is not
listed pay, and the mark on a job without text is not a score."""
import pytest

from backend.models.db import Application, Job, Setting


@pytest.fixture
def make(api_client, test_db):
    test_db.add(Setting(key="dashboard_api_key", value=""))
    test_db.commit()

    def _job(**kw):
        job = Job(external_id="lab1", content_hash="lab1", company="Acme", title="Engineer",
                  url="https://example.com/1", status="applied", **kw)
        test_db.add(job)
        test_db.flush()
        app = Application(job_id=job.id, status="applied")
        test_db.add(app)
        test_db.commit()
        return str(job.id), str(app.id)
    return _job


def _app(api_client, app_id):
    data = api_client.get("/api/applications").json()
    rows = data if isinstance(data, list) else data["applications"]
    return next(a for a in rows if a["id"] == app_id)


def test_an_application_says_when_its_pay_is_an_estimate(api_client, make):
    _job, app_id = make(salary_min=118000, salary_max=118000, salary_source="lca_estimate")
    row = _app(api_client, app_id)
    assert (row["salary_state"], row["salary_source"], row["pay"]) == ("estimated", "lca_estimate", None)
    text = api_client.get(f"/api/applications/{app_id}/prep").json()["text"]
    assert "Estimated salary (from the employer's H-1B filings, not the posting): $118K" in text
    assert "Listed salary" not in text


def test_an_application_carries_the_pay_as_stated(api_client, make):
    _job, app_id = make(pay_min=50, pay_max=62.5, pay_currency="USD", pay_period="hour")
    row = _app(api_client, app_id)
    assert row["salary_state"] == "posted"
    assert row["pay"] == {"min": 50, "max": 62.5, "currency": "USD", "period": "hour"}


def test_the_skipped_mark_is_not_a_score(api_client, make):
    job_id, _app_id = make(cv_scores={"_skipped": True})
    row = api_client.get(f"/api/jobs/{job_id}").json()
    assert row["score_state"] == "skipped"
    assert row["best_score"] == 0
