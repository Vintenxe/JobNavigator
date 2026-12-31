"""Facts a source states about a posting (scraper/_shared/job_facts.py)."""
from datetime import date, datetime, timezone

import pytest

from backend.models.db import Job
from backend.scraper._shared.job_facts import apply_job_facts, normalize_employment, normalize_period, to_datetime


def _job(**kw):
    return Job(external_id="x", **kw)


def test_hourly_and_foreign_pay_keep_their_own_unit_and_leave_the_yearly_columns_alone():
    j = _job()
    assert apply_job_facts(j, {"pay_min": 55, "pay_max": "70.50", "pay_currency": "cad", "pay_period": "hourly"})
    assert (j.pay_min, j.pay_max, j.pay_currency, j.pay_period) == (55.0, 70.5, "CAD", "hour")
    assert j.salary_min is None and j.salary_max is None


def test_an_unknown_unit_stays_unknown():
    j = _job()
    apply_job_facts(j, {"pay_min": 100, "pay_currency": "$", "pay_period": "whenever"})
    assert (j.pay_min, j.pay_currency, j.pay_period) == (100.0, None, None)
    # a later source cannot lend its unit to this amount
    apply_job_facts(j, {"pay_min": 90000, "pay_currency": "USD", "pay_period": "yearly"})
    assert (j.pay_min, j.pay_currency, j.pay_period) == (100.0, None, None)


@pytest.mark.parametrize("bad", [None, "", "nan", float("nan"), float("inf"), 0, -5, True, "competitive", 1e12])
def test_a_non_amount_is_not_pay(bad):
    j = _job()
    assert apply_job_facts(j, {"pay_min": bad}) is False
    assert j.pay_min is None


def test_known_facts_are_kept_but_a_moved_deadline_is_followed():
    j = _job(employment_type="fulltime", requisition_id="R-1")
    apply_job_facts(j, {"employment_type": "contract", "requisition_id": "R-2", "closes_at": "2027-01-10"})
    assert (j.employment_type, j.requisition_id) == ("fulltime", "R-1")
    assert apply_job_facts(j, {"closes_at": "2027-02-10T00:00:00Z"})
    assert j.closes_at == datetime(2027, 2, 10, tzinfo=timezone.utc)
    assert not apply_job_facts(j, {"closes_at": date(2027, 2, 10)})


def test_employment_names():
    assert normalize_employment(["Full-time", "Contract"]) == "contract,fulltime"
    assert normalize_employment("Permanent, Part time") == "fulltime,parttime"
    assert normalize_employment("Rockstar") is None and normalize_employment(None) is None


def test_periods_and_dates():
    assert [normalize_period(p) for p in ("yearly", "per hour", "MONTH", "fortnight", None)] == \
        ["year", "hour", "month", None, None]
    assert to_datetime("not a date") is None and to_datetime(float("nan")) is None
    import pandas as pd
    assert to_datetime(pd.NaT) is None
    assert to_datetime(date(2027, 1, 2)) == datetime(2027, 1, 2, tzinfo=timezone.utc)


# ── facts read from the link and the text (the before_flush listener) ────────

WORKDAY = "https://acme.wd1.myworkdayjobs.com/x/job/Austin/Engineer_R-90001"


def _stored(db, ext="e1", **kw):
    job = Job(external_id=ext, company="Acme", title="Engineer", **{"url": f"https://acme.test/{ext}", **kw})
    db.add(job)
    db.commit()
    return job


@pytest.mark.parametrize("key,number", [
    ("workday:acme:R-90001", "R-90001"), ("oracle:eeho:210001", "210001"), ("oracle:careers.acme.com:77", "77"),
    ("greenhouse:8686811002", None), ("icims:acme:1234", None), ("linkedin:4445868057", None), (None, None)])
def test_only_a_requisition_system_names_a_requisition(key, number):
    from backend.scraper._shared.postings import requisition_of_key
    assert requisition_of_key(key) == number


def test_every_new_job_gets_the_facts_of_its_link_and_text(test_db):
    j = _stored(test_db, url=WORKDAY, description="Active Secret clearance required.\nPay: $45 - $60 per hour.\n"
                                                  "Benefits: medical, dental and 401(k).")
    assert (j.requisition_id, j.clearance) == ("R-90001", "secret")
    assert j.clearance_evidence == "Active Secret clearance required."
    assert (j.pay_min, j.pay_max, j.pay_currency, j.pay_period) == (45, 60, "USD", "hour")
    assert "dental" in j.benefits_evidence
    silent = _stored(test_db, "e2", description="Build things.")
    assert (silent.clearance, silent.benefits_evidence, silent.pay_min, silent.requisition_id) == (None,) * 4


def test_an_estimate_is_never_stated_pay(test_db):
    j = _stored(test_db, salary_min=165000, salary_max=165000, salary_source="lca_estimate", description="A job.")
    from backend.api.routes_jobs import _pay
    assert j.pay_min is None and _pay(j) is None
    hourly = _stored(test_db, "e2", salary_min=165000, salary_max=165000, salary_source="lca_estimate",
                     description="Pay: $45 - $60 per hour.")
    assert (hourly.pay_min, hourly.pay_period, hourly.salary_min) == (45, "hour", 165000)


def test_a_source_figure_is_stated_pay_and_beats_the_text(test_db):
    from backend.api.routes_jobs import _pay
    j = _stored(test_db, salary_min=150000, salary_max=190000, salary_source="levels_fyi", description="Pay: $45 - $60 per hour.")
    assert j.pay_min is None and _pay(j) == {"min": 150000, "max": 190000, "currency": "USD", "period": "year"}
    apply_job_facts(j, {"pay_min": 150000, "pay_max": 190000, "pay_currency": "CAD", "pay_period": "yearly"})
    assert _pay(j) == {"min": 150000, "max": 190000, "currency": "CAD", "period": "year"}
    text = _stored(test_db, "e2", description="Pay: $45 - $60 per hour.")
    apply_job_facts(text, {"pay_min": 50, "pay_max": 65, "pay_currency": "USD", "pay_period": "hour"})
    assert (text.pay_min, text.pay_max) == (50, 65), "read from the text only"
    apply_job_facts(text, {"pay_min": 1, "pay_max": 2})
    assert (text.pay_min, text.pay_max) == (50, 65), "stated by a source"


def test_a_text_that_arrives_later_is_read_and_a_new_text_replaces_the_old_facts(test_db):
    j = _stored(test_db)
    j.description = "Active Secret clearance required. Pay: $45 - $60 per hour."
    test_db.commit()
    assert (j.clearance, j.pay_min) == ("secret", 45)
    j.description = "No clearance required. Pay: $50 - $70 per hour."
    test_db.commit()
    assert (j.clearance, j.pay_min) == ("none_required", 50)
    j.description = "Nothing to say."
    test_db.commit()
    assert (j.clearance, j.clearance_evidence, j.pay_min, j.pay_period) == (None,) * 4


def test_a_new_text_keeps_what_a_source_stated(test_db):
    j = _stored(test_db, description="Old text.", clearance="top_secret", clearance_evidence="Clearance field: Top Secret")
    apply_job_facts(j, {"pay_min": 90, "pay_currency": "USD", "pay_period": "hour"})
    j.description = "New text."
    test_db.commit()
    assert (j.clearance, j.pay_min) == ("top_secret", 90)


def test_an_employer_link_found_later_gives_the_requisition(test_db):
    j = _stored(test_db, url="https://www.linkedin.com/jobs/view/4445868057")
    assert j.requisition_id is None
    j.posting_key = "workday:acme:R-90001"
    test_db.commit()
    assert j.requisition_id == "R-90001"


def test_a_reader_that_fails_does_not_stop_the_job(test_db, monkeypatch, caplog):
    monkeypatch.setattr("backend.analyzer.posting_facts.read_clearance", lambda _t: 1 / 0)
    j = _stored(test_db, description="Private words.")
    assert j.id is not None and "ZeroDivisionError" in caplog.text and "Private words" not in caplog.text


def test_a_salary_line_is_read_with_the_jobs_country():
    ca, us = _job(loc_country="CA"), _job(loc_country="US")
    for j in (ca, us):
        apply_job_facts(j, {"pay_text": "$80,000 - $90,000 a year"})
    assert (ca.pay_min, ca.pay_currency, us.pay_currency) == (80000, None, "USD")
    empty = _job()
    assert apply_job_facts(empty, {"pay_text": "Competitive"}) is False


def test_ages_and_job_posting_data():
    from backend.scraper._shared.job_facts import ld_facts
    now = datetime.now(timezone.utc)
    assert 47.9 < (now - to_datetime("2 days ago")).total_seconds() / 3600 < 48.1
    assert to_datetime("Posted 3 hours ago") and to_datetime("yesterday") and to_datetime("Today")
    assert to_datetime("30+ days ago") is None and to_datetime("2 months ago") is None
    j = _job()
    apply_job_facts(j, ld_facts({"datePosted": "2027-01-02", "validThrough": "2027-02-01T00:00", "employmentType": ["FULL_TIME", "CONTRACTOR"],
                                 "baseSalary": {"currency": "EUR", "value": {"minValue": 20, "maxValue": 25, "unitText": "HOUR"}}}))
    assert (j.employment_type, j.pay_min, j.pay_max, j.pay_currency, j.pay_period) == ("contract,fulltime", 20, 25, "EUR", "hour")
    assert j.posted_at.day == 2 and j.closes_at.month == 2
    assert ld_facts(None) == {} and ld_facts({"baseSalary": "12"})["pay_min"] is None


def test_stored_jobs_are_read_once_and_only_their_empty_facts_change(test_db):
    from sqlalchemy import text
    from backend.models.db import Setting
    from backend.seed import JOB_FACTS_MIGRATED_KEY, migrate_job_facts
    a = _stored(test_db, url=WORKDAY, description="Active Secret clearance required. Pay: $45 - $60 per hour.",
                status="applied", saved=True, cv_scores={"x": 70}, best_cv_score=70)
    b = _stored(test_db, "e2", description="Active Secret clearance required.")
    for c in ("requisition_id", "clearance", "clearance_evidence", "pay_min", "pay_max", "pay_currency", "pay_period"):
        test_db.execute(text(f"update jobs set {c} = null"))
    test_db.execute(text("update jobs set clearance = 'ts_sci', clearance_evidence = 'mine' where external_id = 'e2'"))
    test_db.commit()
    cols = [c.name for c in Job.__table__.columns]
    row = lambda ext: dict(test_db.execute(Job.__table__.select().where(Job.__table__.c.external_id == ext)).mappings().one())  # noqa: E731
    before = {e: row(e) for e in ("e1", "e2")}
    assert migrate_job_facts(test_db, batch=1) == 1
    after = {e: row(e) for e in ("e1", "e2")}
    changed = {c for c in cols if after["e1"][c] != before["e1"][c]}
    assert changed == {"requisition_id", "clearance", "clearance_evidence", "pay_min", "pay_max", "pay_currency", "pay_period"}
    assert after["e2"] == before["e2"]
    test_db.expire_all()
    assert (a.clearance, b.clearance) == ("secret", "ts_sci")
    assert migrate_job_facts(test_db) == 0      # the marker
    test_db.query(Setting).filter(Setting.key == JOB_FACTS_MIGRATED_KEY).delete()
    test_db.commit()
    assert migrate_job_facts(test_db) == 0      # nothing left to fill
    from backend.api.routes_settings import _HIDDEN_KEYS
    assert JOB_FACTS_MIGRATED_KEY in _HIDDEN_KEYS
