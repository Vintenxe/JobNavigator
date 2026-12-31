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
