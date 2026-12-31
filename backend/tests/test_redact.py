"""backend/redact.py: credentials out of stored error texts, the rest of the text kept."""
import pytest

from backend.redact import scrub

KEY = "sk-" + "ant-api03-" + "Zx9" * 8          # joined here so that no scanner takes it for a real one
JWT = "eyJ" + "hbGciOiJIUzI1" + "." + "eyJzdWIiOiIx" + "." + "abc123"
BOT = "123456789:" + "AAbbCC12" * 5


@pytest.mark.parametrize("text,secret", [
    (f"401: Incorrect API key provided: {KEY}.", KEY),
    ("Incorrect API key provided: sk-proj-****************a1B2", "a1B2"),
    (f"headers {{'Authorization': 'Bearer {KEY}'}}", KEY),
    ("Authorization: Bearer abcDEF123456", "abcDEF123456"),
    ("Authorization: Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
    ("GET https://api.example.com/v1?key=abc123&page=2 failed", "abc123"),
    ("https://x.example/cb?a=1&access_token=zzz.yyy failed", "zzz.yyy"),
    ("https://dana:hunter2@careers.example.com/jobs: Timeout", "hunter2"),
    ("socks5://u:p%40ss@10.0.0.2:1080 refused", "p%40ss"),
    ('{"api_key": "abcdef123456"}', "abcdef123456"),
    ("x-api-key: 9f8e7d6c5b", "9f8e7d6c5b"),
    ("password=short", "short"),
    ("cookie li_at=AQEDAR; path=/", "AQEDAR"),
    (f"token {JWT} expired", "eyJzdWIiOiIx"),
    (f"POST https://api.telegram.org/bot{BOT}/sendMessage 404", BOT),
    ("AIza" + "Sy" + "B" * 33 + " is not valid", "SyBBB"),
    ("apify_api_" + "q1w2e3r4t5y6", "q1w2e3r4t5y6"),
])
def test_credentials_are_hidden(text, secret):
    out = scrub(text)
    assert secret not in out
    assert scrub(out) == out


@pytest.mark.parametrize("text", [
    "The provider answered 429: rate limit reached, max_tokens: 4096, retry after 20s",
    "https://boards.example.com/acme/jobs?gh_jid=123&page=2: ReadTimeout",
    "password: required",
    "Bearer authentication is required",
    "The reply could not be read: the total must be from 0 to 100",
    "Every query failed: Indeed: 503",
    "tokenizer sk-learn-like name, C++ @ Acme, dana@example.com",
    "column jobs.key_word = 5",
])
def test_ordinary_text_stays(text):
    assert scrub(text) == text


def test_none_and_other_types():
    assert scrub(None) is None and scrub("") == ""
    assert scrub(ValueError("https://a:b@x.example/")) == "https://x.example/"
    assert len(scrub("a" * 200_000)) == 200_000


def test_every_store_uses_it(test_db, monkeypatch):
    """Job.score_error, llm_call_log.error, JobRun.error and result, ScrapeLog.error."""
    import uuid
    from backend import job_monitor
    from backend.analyzer.llm_logger import log_llm_call
    from backend.analyzer.score_meta import note_failure
    from backend.models.db import Company, Job, JobRun, LlmCallLog, ScrapeLog, Search, SessionLocal
    from backend.scraper.orchestrator import _record_search_log
    from backend.scraper.sources.company_pages import record_company_scrape_log
    text = f"401 for {KEY} at https://dana:hunter2@x.example/jobs"
    job = Job(external_id="e1", company="Acme", title="Dev", url="https://x.example/1")
    search, company = Search(name="S", search_mode="keyword"), Company(name="Acme")
    test_db.add_all([job, search, company])
    note_failure(job, text)
    test_db.commit()
    log_llm_call("score_light", "openai", "m", {}, success=False, error=text)
    run_id = uuid.uuid4()
    job_monitor._insert_job_run(run_id, "search_run", "manual", None)
    job_monitor._finish_job_run(run_id, "failed", f"S - {text}", text)
    _record_search_log(test_db, search, {"error": text})
    record_company_scrape_log(company.id, "Acme", {"error": text}, db=test_db)
    db = SessionLocal()
    try:
        stored = [db.query(Job).one().score_error, db.query(LlmCallLog).one().error, db.query(JobRun).one().error,
                  db.query(JobRun).one().result_summary, *(r.error for r in db.query(ScrapeLog))]
    finally:
        db.close()
    assert len(stored) == 6
    for value in stored:
        assert "401 for ***" in value and "hunter2" not in value and "x.example/jobs" in value
