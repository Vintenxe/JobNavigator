"""Searches with several terms on a real PostgreSQL: the columns, a run, two runs at once."""
import threading

import pytest
from sqlalchemy import text

from backend.accounts.context import use_account
from backend.models import db as m
from backend.scraper._shared import run_control
from backend.scraper._shared.sightings import Seen, note_sightings
from backend.tests.pg_support import needs_pg, pg_fresh, pg_upgraded  # noqa: F401
from backend.tests.test_search_groups import _overlapping, _row, boards  # noqa: F401

pytestmark = needs_pg

TERMS = [{"term": '"network engineer" OR cisco, senior', "enabled": True}, {"term": "Ingénieur réseau", "enabled": False}]


@pytest.fixture
def owner(pg_fresh):  # noqa: F811
    with pg_fresh.connect() as c:
        account = c.execute(text("select id from accounts where role = 'owner'")).scalar()
    with use_account(account):
        yield account


def _search(**kw):
    db = m.SessionLocal()
    s = m.Search(name="Group", search_mode="keyword", sources=["indeed", "linkedin"], **kw)
    db.add(s)
    db.commit()
    return db, s


def test_the_group_columns_come_back_as_they_were(owner):
    db, s = _search(search_term="x", search_terms=TERMS, job_types=["fulltime", "contract"], group_budget=40,
                    category="Core", priority=3)
    log = m.ScrapeLog(search_id=s.id, source="jobspy", query_breakdown={"totals": {"terms": 2}, "queries": [], "notes": []})
    db.add(log)
    db.commit()
    db.expire_all()
    s = db.query(m.Search).filter(m.Search.name == "Group").one()
    assert (s.search_terms, s.job_types, s.group_budget, s.category, s.priority) == (
        TERMS, ["fulltime", "contract"], 40, "Core", 3)
    assert s.title_exclude_keywords == []
    assert db.query(m.ScrapeLog).filter(m.ScrapeLog.search_id == s.id).one().query_breakdown["totals"] == {"terms": 2}
    db.close()


def test_an_upgraded_search_is_still_one_literal_query(pg_upgraded):  # noqa: F811
    from backend.accounts.context import unscoped
    from backend.scraper.query_plan import expand
    db = m.SessionLocal()
    with unscoped():
        legacy = db.query(m.Search).filter(m.Search.name.like("Legacy, comma%")).all()
        assert len(legacy) == 2
        for s in legacy:
            assert [q.term for q in expand(s).queries] == ['"network engineer", OR (sysadmin AND linux)']
            assert s.title_exclude_keywords == ["intern", "junior", "associate"]
    db.close()


def test_a_run_stores_each_posting_once_and_a_second_run_nothing(owner, boards):  # noqa: F811
    from backend.scraper.sources import jobspy as js
    _overlapping(boards)
    db, s = _search(search_term="a", search_terms=[{"term": t, "enabled": True} for t in "abc"])
    first, second = js._run_sync(s), js._run_sync(s)
    assert (first["error"], first["new_jobs"], second["new_jobs"]) == (None, 4, 0)
    db.expire_all()
    assert db.query(m.Job).count() == 4 and db.query(m.JobSighting).count() == 7
    assert {x.times_seen for x in db.query(m.JobSighting).all()} == {2}
    db.close()


def test_a_run_given_up_just_before_its_commit_rolls_back(owner, boards, monkeypatch):  # noqa: F811
    from backend.scraper.sources import jobspy as js
    _overlapping(boards)
    db, s = _search(search_term="a", search_terms=[{"term": t, "enabled": True} for t in "abc"])
    real, given_up = js.note_sightings, []

    def _late(session, seen, search):
        real(session, seen, search)
        given_up.append(run_control.current().abandon())
    monkeypatch.setattr(js, "note_sightings", _late)
    with run_control.running(s.id):
        js._run_sync(s)
    db.expire_all()
    assert given_up == [None] and db.query(m.Job).count() == 0 and db.query(m.JobSighting).count() == 0
    db.close()


def test_two_runs_that_see_the_same_job_at_once_keep_one_sighting(owner):
    db, s = _search(search_term="a")
    db.add(m.Job(external_id="e1", company="Acme", title="Engineer", url="https://x.test/1"))
    db.commit()
    sid, together, errors = s.id, threading.Barrier(2), []

    def _see():
        with use_account(owner):
            session = m.SessionLocal()
            try:
                together.wait(10)
                for _ in range(20):
                    note_sightings(session, [Seen("e1", "jobspy_indeed", "a"), Seen("e1", "jobspy_linkedin", "b")],
                                   search_id=sid)
                    session.commit()
            except Exception as e:
                errors.append(e)
            finally:
                session.close()
    threads = [threading.Thread(target=_see) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert errors == []
    db.expire_all()
    assert db.query(m.JobSighting).count() == 2
    db.close()


def test_two_runs_that_add_the_same_postings_at_once_store_them_once(owner, boards):  # noqa: F811
    from backend.scraper.sources import jobspy as js
    boards.rows = {t: [_row("indeed", n) for n in range(30)] for t in "ab"}
    both = [_search(search_term=t) for t in "ab"]
    results, together = [], threading.Barrier(2)
    boards.before = lambda kw: together.wait(10)

    def _go(search):
        with use_account(owner):
            results.append(js._run_sync(search))
    threads = [threading.Thread(target=_go, args=(s,)) for _, s in both]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert [r["error"] for r in results] == [None, None]
    assert sum(r["new_jobs"] for r in results) == 30
    db = both[0][0]
    db.expire_all()
    assert db.query(m.Job).count() == 30 and db.query(m.JobSighting).count() == 60
    for session, _ in both:
        session.close()


@pytest.mark.asyncio
async def test_the_health_alert_counts_only_runs_that_asked(owner, monkeypatch):
    from backend.notifier import telegram
    from backend.scheduler import check_scrape_health
    sent = []

    async def alert(message):
        sent.append(message)
    monkeypatch.setattr(telegram, "send_system_alert", alert)
    db = m.SessionLocal()
    waited = {"totals": {}, "queries": [], "notes": [], "not_asked": True}
    for source, breakdowns in (("waits", [waited] * 3), ("fails", [None, {"totals": {}}, waited, {"stopped": True}])):
        for breakdown in breakdowns:
            db.add(m.ScrapeLog(source=source, jobs_found=0, error="x", query_breakdown=breakdown))
    db.commit()
    db.close()
    await check_scrape_health()
    assert len(sent) == 1 and "fails" in sent[0] and "waits" not in sent[0]
