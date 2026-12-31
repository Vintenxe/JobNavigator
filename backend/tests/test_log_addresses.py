"""What the logs may repeat of an address a user saved: its host and path. Its query holds search
terms, filters and tokens, and a login may stand before the host. Every ATS handler is run the way
a company scrape runs it, against answers that take it through its filter and failure lines."""
import importlib
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from backend.models.db import Search
from backend.scraper._shared.url_safety import loggable_url
from backend.scraper.ats import generic, google, meta, workday
from backend.scraper.sources import company_pages, freehire, levelsfyi

SECRET, NUMBER = "zzsentinel", "987654321"      # a filter's value; Greenhouse reads numbers only
LOGIN = "dana:hunter2@"


@pytest.mark.parametrize("url,shown", [
    ("https://careers.acme.com/jobs?q=nurse&token=abc#/list", "https://careers.acme.com/jobs"),
    ("https://dana:pw@careers.acme.com:8443/jobs", "https://careers.acme.com:8443/jobs"),
    ("https://acme.com/#q=nurse", "https://acme.com/"),
    ('POST|https://dana:pw@acme.com/widgets?x=1|{"keywords": "nurse"}', "https://acme.com/widgets"),
    ("POST|", ""), ("", ""), (None, ""), ("nonsense", "nonsense"),
])
def test_loggable_url(url, shown):
    assert loggable_url(url) == shown


ADDRESSES = {
    "workday": f"https://{LOGIN}acme.wd5.myworkdayjobs.com/Careers?locations={SECRET}",
    "workday_bad": f"https://{LOGIN}acme.wd5.myworkdayjobs.com/?q={SECRET}",
    "greenhouse": f"https://{LOGIN}job-boards.greenhouse.io/acme?departments[]={NUMBER}&offices[]={NUMBER}"
                  f"&offices[]={SECRET}",
    "lever": f"https://{LOGIN}jobs.lever.co/acme?team={SECRET}",
    "ashby": f"https://{LOGIN}jobs.ashbyhq.com/acme?departmentId={SECRET}&locationId={SECRET}",
    "oracle_hcm": f"https://{LOGIN}acme.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs"
                  f"?keyword={SECRET}&locationId={SECRET}",
    "phenom": f'POST|https://{LOGIN}careers.acme.com/widgets?t={SECRET}|{{"ddoKey": "refineSearch", '
              f'"keywords": "{SECRET}", "selected_fields": {{"category": ["{SECRET}"]}}}}',
    "talentbrew": f"https://{LOGIN}careers.acme.com/search-jobs/results?Keywords={SECRET}",
    "rippling": f"https://{LOGIN}ats.rippling.com/acme/jobs?department={SECRET}&workLocation={SECRET}&searchTerm={SECRET}",
    "smartrecruiters": f"https://{LOGIN}careers.smartrecruiters.com/acme?country={SECRET}&q={SECRET}",
    "amazon": f"https://{LOGIN}www.amazon.jobs/en/search?base_query={SECRET}",
    "uber": f"https://{LOGIN}jobs.uber.com/en/jobs/?team={SECRET}&keyword={SECRET}",
    "google": f"https://{LOGIN}www.google.com/about/careers/applications/jobs/results?q={SECRET}",
    "meta": f"https://{LOGIN}www.metacareers.com/jobs?q={SECRET}",
    "generic": f"https://{LOGIN}careers.acme.com/open-roles?q={SECRET}",
}
# One posting in every shape at once; each handler reads its own keys. The sentinel is also what
# the board calls the filtered department, so a line that names what a filter resolved to shows.
_PLACE = {"id": int(NUMBER), "name": SECRET, "location": "Austin"}
ANSWER = {"jobs": [{"id": 1, "title": "Program Manager", "absolute_url": "https://a.example/1", "location": {"name": "Austin"},
                    "departments": [_PLACE], "offices": [_PLACE]}],
          "totalFound": 0, "content": [], "items": [], "hits": 0, "total": 0, "jobPostings": [], "results": ""}
ASHBY_PAGE = (f'{{"departmentId":"{SECRET}","departmentName":"{SECRET}","locationId":"{SECRET}",'
              f'"locationName":"{SECRET}"}}')


class _BrowserError(Exception):
    """Playwright's text: the address on the first line, and again in the call log."""


class _Browser:
    async def close(self):
        return None

    async def new_context(self, **kw):
        raise _BrowserError(f"Page.goto: net::ERR_FAILED at https://{LOGIN}acme.example/jobs?q={SECRET}\n"
                            f"Call log:\n  - navigating to \"https://acme.example/jobs?q={SECRET}\"")


def _answers(kind):
    async def handle(self, request):
        if kind == "refused":
            return httpx.Response(503, text="busy", request=request)
        if kind == "gone":
            return httpx.Response(404, text="gone", request=request)
        if kind == "not json":
            return httpx.Response(200, text="<html>", request=request)
        if kind == "broken":
            raise httpx.ConnectError(f"no route to {request.url}?q={SECRET}")
        if "ashbyhq.com" in request.headers["host"] and "api." not in request.headers["host"]:
            return httpx.Response(200, text=ASHBY_PAGE, request=request)
        return httpx.Response(200, json=ANSWER, request=request)
    return handle


def _own_lines(caplog):
    return "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("jobnavigator"))


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["answers", "refused", "gone", "not json", "broken"])
@pytest.mark.parametrize("ats", ADDRESSES)
async def test_a_company_scrape_logs_no_filter_value_and_no_login(monkeypatch, caplog, ats, kind):
    async def no_wait(_seconds):
        return None
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _answers(kind))
    monkeypatch.setattr(workday.asyncio, "sleep", no_wait)
    caplog.set_level(logging.DEBUG)
    company = SimpleNamespace(name="Acme", max_pages=2, wait_for_selector=None)
    await company_pages._fetch_postings(company, [ADDRESSES[ats]], _Browser())
    lines = _own_lines(caplog)
    assert lines, "the run logged nothing, so this proves nothing"
    for secret in (SECRET, NUMBER, "hunter2"):
        assert secret not in lines


def test_every_ats_handler_is_in_the_scan():
    names = {p.stem for p in Path(workday.__file__).parent.glob("*.py")} - {"__init__", "_descriptions"}
    assert names <= set(ADDRESSES)
    for module in names - {"generic"}:
        handler = importlib.import_module(f"backend.scraper.ats.{module}")
        assert getattr(handler, f"is_{module}")(ADDRESSES[module]), module


@pytest.mark.asyncio
async def test_a_blocked_page_request_is_named_without_its_query(caplog):
    caught = {}

    class Page:
        async def route(self, pattern, handler):
            caught["handler"] = handler

    class Route:
        request = SimpleNamespace(url=f"https://acme.example/similar_positions?q={SECRET}")

        async def abort(self):
            return None
    caplog.set_level(logging.DEBUG)
    await generic._setup_route_blocks(Page())
    await caught["handler"](Route())
    assert "https://acme.example/similar_positions" in caplog.text and SECRET not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("source,fields", [
    (freehire, {"search_mode": "freehire", "direct_url": f"https://freehire.me/jobs?skills={SECRET}"}),
    (levelsfyi, {"search_mode": "levels_fyi", "direct_url": f"https://www.levels.fyi/jobs?searchText={SECRET}"}),
])
async def test_a_failed_search_keeps_its_filters_out_of_the_log_and_the_run(test_db, monkeypatch, caplog, source, fields):
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _answers("refused"))

    async def browser():
        return SimpleNamespace(stop=no_wait), _Browser()

    async def no_wait(*_a):
        return None
    monkeypatch.setattr(levelsfyi, "_get_browser", browser)
    monkeypatch.setattr(levelsfyi.asyncio, "sleep", no_wait)
    search = Search(name="S", active=True, results_wanted=10, company_exclude=[], **fields)
    test_db.add(search)
    test_db.commit()
    caplog.set_level(logging.DEBUG)
    result = await source.run(search)
    lines = _own_lines(caplog)
    assert lines and SECRET not in lines + json.dumps(result, default=str)
    if source is freehire:
        assert "503" in result["error"]
