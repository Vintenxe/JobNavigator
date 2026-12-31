"""What a stopped, failed or timed-out search leaves in the run history."""
import asyncio

import pytest

from backend.models.db import Company, ScrapeLog, Search
from backend.scraper import orchestrator
from backend.scraper._shared import run_control
from backend.tests.r4_support import client  # noqa: F401 (fixture)


def _levels(db, name="Levels", **kw):
    s = Search(name=name, search_mode="levels_fyi", direct_url="https://www.levels.fyi/jobs?x=1", **kw)
    db.add(s)
    db.commit()
    return s


@pytest.fixture
def hangs(monkeypatch):
    started = []

    async def run(search, shared=None):
        started.append(search.id)
        await asyncio.Event().wait()
    monkeypatch.setattr("backend.scraper.sources.levelsfyi.run", run)
    return started


@pytest.mark.asyncio
async def test_a_manual_run_that_times_out_has_a_row(test_db, hangs, monkeypatch):
    search = _levels(test_db)
    monkeypatch.setattr(orchestrator, "search_timeout_minutes", lambda: 0.001)
    with pytest.raises(RuntimeError, match="did not finish"):
        await orchestrator._run_search_by_id(str(search.id))
    row = test_db.query(ScrapeLog).one()
    assert row.search_id == search.id and "did not finish" in row.error and row.run_id is not None and not row.is_warning
    test_db.refresh(search)
    assert search.last_run_at is not None


@pytest.mark.asyncio
async def test_a_second_run_of_a_running_search_writes_no_row(test_db):
    search = _levels(test_db)
    with run_control.running(search.id), pytest.raises(run_control.SearchAlreadyRunning):
        await orchestrator._run_search_by_id(str(search.id))
    assert test_db.query(ScrapeLog).count() == 0


@pytest.mark.asyncio
async def test_a_stopped_source_says_so_in_run_all(client, test_db, hangs):
    search = _levels(test_db, active=True)
    task = asyncio.create_task(orchestrator.run_all(force=True))
    for _ in range(500):
        if hangs:
            break
        await asyncio.sleep(0.01)
    run_control.active(search.id).stop()
    await asyncio.wait_for(task, 30)
    row = test_db.query(ScrapeLog).filter(ScrapeLog.search_id == search.id).one()
    assert row.error is None and not row.is_warning and row.query_breakdown["stopped"] is True
    log, = [r for r in client.get("/api/scrape-log").json() if r["search_id"] == str(search.id)]
    assert log["stopped"] is True
    listed, = client.get("/api/searches").json()
    assert listed["last_run_stopped"] is True and listed["last_query_breakdown"] is None and listed["last_error"] is None


def test_a_stopped_group_keeps_its_breakdown(client, test_db):
    s = Search(name="Group", search_mode="keyword", search_term="a")
    test_db.add(s)
    test_db.commit()
    breakdown = {"totals": {"terms": 2, "queries": 2}, "queries": [], "notes": ["x"]}
    orchestrator._record_search_log(test_db, s, {"stopped": True, "query_breakdown": breakdown})
    listed, = client.get("/api/searches").json()
    assert listed["last_run_stopped"] is True and listed["last_query_breakdown"]["totals"]["terms"] == 2
    assert "stopped" not in breakdown
    orchestrator._record_search_log(test_db, s, {})
    assert client.get("/api/searches").json()[0]["last_run_stopped"] is False


def test_rows_from_before_are_served_without_a_login(client, test_db):
    c = Company(name="Acme", active=True, scrape_urls=["https://acme.example"])
    s = _levels(test_db, active=True)
    test_db.add(c)
    test_db.flush()
    text = "https://dana:hunter2@acme.example/jobs: TimeoutError: x"
    for _ in range(3):
        test_db.add_all([ScrapeLog(source="p", company_id=c.id, error=text), ScrapeLog(source="p", search_id=s.id, error=text)])
    test_db.commit()
    for path in ("/api/scrape-log", "/api/searches", "/api/companies", "/api/health/entities"):
        body = client.get(path).text
        assert "acme.example/jobs" in body and "hunter2" not in body, path


@pytest.mark.asyncio
async def test_a_company_address_with_a_login_is_not_repeated(test_db, monkeypatch, caplog):
    from backend.scraper.sources import company_pages

    async def fails(url, **k):
        raise RuntimeError(f"could not open {url}")
    monkeypatch.setattr(company_pages, "_dispatch_ats", fails)
    c = Company(name="Acme", scrape_urls=["https://dana:hunter2@jobs.lever.co/acme"])
    test_db.add(c)
    test_db.commit()
    result = await company_pages.scrape_single_career_page(c)
    assert "jobs.lever.co/acme" in result["error"] and "hunter2" not in result["error"] + caplog.text
