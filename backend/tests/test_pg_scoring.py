"""Scoring writes on a real PostgreSQL: the row lock, the JSON columns and the sweep's query."""
import threading
from datetime import datetime, timedelta, timezone

import pytest

from backend.accounts.context import unscoped, use_account
from backend.analyzer import cv_scorer as cs
from backend.analyzer import score_meta as M
from backend.analyzer.score_keys import ScoringSet
from backend.models import db as m
from backend.tests.pg_support import needs_pg, pg_fresh  # noqa: F401

pytestmark = needs_pg


@pytest.fixture
def owner(pg_fresh):  # noqa: F811
    with unscoped():
        db = m.SessionLocal()
        account_id = db.query(m.Account.id).filter(m.Account.role == "owner").scalar()
        db.close()
    with use_account(account_id):
        yield account_id


def _set(label, key):
    s = ScoringSet()
    s.add(label, f"text of {label}", key)
    return s


def _job(**kw):
    db = m.SessionLocal()
    try:
        job = m.Job(external_id=kw.pop("external_id", "pg-1"), title="Engineer", description="A synthetic posting. " * 9, **kw)
        db.add(job)
        db.commit()
        return job.id
    finally:
        db.close()


def test_two_runs_of_one_job_both_keep_their_scores(owner):
    jid = _job()
    first = m.SessionLocal()
    job = cs.locked_job(first, jid)
    done = threading.Event()

    def second():
        with use_account(owner):      # a thread starts without the account
            db = m.SessionLocal()
            try:
                row = cs.locked_job(db, jid)      # waits for the first run's commit
                M.apply_score_result(row, {"scores": {"Tailored": 90}}, _set("Tailored", "Tailored"), "light")
                db.commit()
            finally:
                db.close()
                done.set()
    t = threading.Thread(target=second)
    t.start()
    assert not done.wait(0.5)
    M.apply_score_result(job, {"scores": {"Persona": 70}}, _set("Persona", "Persona"), "light")
    first.commit()
    first.close()
    assert done.wait(10)
    t.join()
    db = m.SessionLocal()
    row = db.query(m.Job).filter(m.Job.id == jid).one()
    assert row.cv_scores == {"Persona": 70, "Tailored": 90} and row.best_cv == "Tailored" and row.best_cv_score == 90
    assert set(row.score_meta) == {"Persona", "Tailored"}
    assert M.stale_reasons_for(db, [row])[jid]["Tailored"] == []      # made without hashes: nothing to compare
    db.close()


def test_the_sweep_query_runs_and_waits_only_for_rejected_replies(owner):
    now = datetime.now(timezone.utc)
    never = _job(external_id="a")
    outage = _job(external_id="b", score_error="provider down", score_error_at=now)
    rejected = _job(external_id="c", score_error="The model's reply was rejected: x", score_error_at=now)
    long_ago = _job(external_id="d", score_error="The model's reply was rejected: x", score_error_at=now - timedelta(days=2))
    db = m.SessionLocal()
    got = {i for (i,) in db.query(m.Job.id).filter(cs.unscored_filter(), cs._retry_due())}
    db.close()
    assert got == {never, outage, long_ago} and rejected not in got
