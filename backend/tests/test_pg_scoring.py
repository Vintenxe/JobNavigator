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


@pytest.mark.parametrize("others", [0, 3])
def test_every_list_takes_the_stale_filter(owner, others):
    """The lists select DISTINCT values, which PostgreSQL refuses over a JSON column; `others` fresh
    jobs decide whether the clause names the stale ones or the fresh ones."""
    from fastapi.testclient import TestClient
    import backend.main as main
    entry = {"depth": "light", "run_depth": "light", "posting_hash": "text." + "0" * 16 + ".-" * 7}
    old = _job(external_id="old", company="Old Co", source="x", score_meta={"a": entry}, best_cv="a", best_cv_score=70)
    for i in range(others):
        _job(external_id=f"f{i}", company="New Co", source="y", score_meta={"a": {"depth": "light"}}, best_cv="a", best_cv_score=70)
    _job(external_id="unscored", company="None Co", source="z")
    client = TestClient(main.app)

    def get(path):
        r = client.get(f"/api/jobs{path}score_state=stale")
        assert r.status_code == 200, r.text
        return r.json()
    assert [j["id"] for j in get("?")["jobs"]] == [str(old)]
    assert get("/companies/list?") == ["Old Co"] and get("/sources/list?") == ["x"]
    assert get("/companies/list?counts=1&") == [{"name": "Old Co", "count": 1}]
    assert [(r["name"], r["count"]) for r in get("/facets?")["sources"]] == [("x", 1)]


def test_a_start_fills_the_posting_hashes_that_are_missing_once(owner):
    from sqlalchemy import text
    from backend.seed import fill_posting_hashes
    ids = [_job(external_id=f"h{i}", score_meta={"a": {"depth": "light"}}) for i in range(5)]
    unscored = _job(external_id="plain")
    db = m.SessionLocal()
    want = {j.id: j.posting_hash for j in db.query(m.Job)}
    assert want[unscored] is None and all(want[i] for i in ids)
    db.execute(text("update jobs set posting_hash = null"))
    db.commit()
    assert fill_posting_hashes(db, batch=2) == 5 and fill_posting_hashes(db) == 0
    db.expire_all()
    assert {j.id: j.posting_hash for j in db.query(m.Job)} == want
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


def test_the_pass_takes_what_any_scoring_search_found(owner):
    """The sweep's predicate, its order and the finders, on the real JSON and boolean columns."""
    now = datetime.now(timezone.utc)
    db = m.SessionLocal()
    resume = m.Resume(name="B", is_base=True, template="inter", json_data={"summary": "Routed packets."})
    off = m.Search(name="off", auto_scoring_depth="off")
    full = m.Search(name="full", auto_scoring_depth="full")
    db.add_all([resume, off, full])
    db.flush()
    full.selected_resume_ids = [str(resume.id), "persona"]
    db.commit()
    off_id, full_id = off.id, full.id
    jobs = {n: _job(external_id=n, status="new", search_id=sid, discovered_at=now - timedelta(hours=h), **kw) for n, sid, h, kw in (
        ("own", full_id, 1, {}), ("seen", off_id, 0, {}), ("legacy", None, 2, {}), ("dropped", off_id, 3, {}), ("only-off", off_id, 4, {}),
        ("failed", full_id, 0, {"score_error": "down", "score_error_at": now}), ("scored", full_id, 0, {"cv_scores": {"x": 1}}))}
    for name, kept in (("seen", True), ("legacy", None), ("dropped", False)):
        db.add(m.JobSighting(job_id=jobs[name], search_id=full_id, origin_key=name, kept=kept))
    db.commit()
    assert cs.pass_due(0) is True
    q = db.query(m.Job).filter(cs.unscored_filter(), cs._retry_due(), cs._due(db, "new"))
    rows = q.order_by(m.Job.score_error_at.isnot(None), m.Job.discovered_at.desc().nullslast(), m.Job.id).all()
    assert [r.external_id for r in rows] == ["seen", "own", "failed"]      # "legacy": not known to be kept
    found = cs.finders_of(db, db.query(m.Job).all())
    assert [s.name for s in found[jobs["seen"]]] == ["full", "off"] and [s.name for s in found[jobs["dropped"]]] == ["off"]
    assert list(cs._texts_for_job(db, None, found[jobs["seen"]])) == ["B"]
    db.close()
