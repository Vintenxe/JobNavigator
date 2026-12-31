"""Links with a script scheme, secrets in exports and logs, and secrets read from files."""
import io
import json
import logging
import zipfile

import pytest

from backend.config import read_secret
from backend.models.db import Job, Search, Setting, is_web_link


@pytest.fixture
def client(api_client, test_db, monkeypatch):
    async def nothing(*a, **k):
        return None
    monkeypatch.setattr("backend.api.routes_applications._cache_job_page", nothing)
    monkeypatch.setattr("backend.api.routes_applications._fetch_and_store_description", nothing)
    monkeypatch.setattr("backend.analyzer.h1b_checker.fetch_h1b_for_company_id", nothing)
    test_db.add(Setting(key="dashboard_api_key", value=""))
    test_db.commit()
    return api_client


# ── Job links ────────────────────────────────────────────────────────────────

SCRIPTED = ["javascript:alert(1)", " JaVaScRiPt:alert(1)", "java\tscript:alert(1)", "\x01javascript:alert(1)",
            "data:text/html,<script>1</script>", "file:///etc/passwd", "vbscript:x", "blob:https://x/1",
            "javascript:1/x", "view-source:https://x.com"]
WEB = ["https://x.com/a", "HTTP://x.com", "www.x.com/jobs/1", "x.com:8080/jobs", "/jobs/1", "", None]


@pytest.mark.parametrize("link", SCRIPTED)
def test_a_scraped_link_with_another_scheme_is_blanked(link):
    assert not is_web_link(link)
    job = Job(title="T", company="C", url=link, apply_url=link)
    assert job.url == "" and job.apply_url is None


@pytest.mark.parametrize("link", WEB)
def test_web_links_are_kept(link):
    assert is_web_link(link)
    job = Job(title="T", company="C", url=link, apply_url=link)
    assert (job.url, job.apply_url) == (link, link)


def test_both_links_still_lose_control_characters():
    job = Job(url="https://x.com/a\x00b", apply_url="https://x.com/a\x00b")
    assert job.url == job.apply_url == "https://x.com/ab"


@pytest.mark.parametrize("path,status", [("/api/jobs/manual", 400), ("/api/jobs/save-from-extension", 400),
                                         ("/api/applications", 422)])
def test_a_typed_link_is_refused_where_it_is_saved(client, test_db, path, status):
    body = {"title": "Program Manager", "company": "Acme"}
    for link in ("javascript:alert(1)", "file:///etc/passwd"):
        r = client.post(path, json={**body, "url": link})
        assert r.status_code == status and "web address" in r.json()["detail"]
    assert test_db.query(Job).count() == 0
    assert client.post(path, json={**body, "url": "https://acme.com/jobs/1"}).status_code == 200


# ── Search addresses ─────────────────────────────────────────────────────────

def test_a_search_address_is_checked_when_it_changes(client, test_db):
    base = {"name": "L", "search_mode": "levels_fyi"}
    r = client.post("/api/searches", json={**base, "direct_url": "http://10.0.0.1/jobs?levels.fyi"})
    assert r.status_code == 422 and "private" in r.json()["detail"]
    assert client.post("/api/searches", json={**base, "direct_url": "https://www.levels.fyi/jobs"}).status_code == 200

    s = Search(name="old", search_mode="levels_fyi", direct_url="http://10.0.0.1/jobs?levels.fyi")
    test_db.add(s)
    test_db.commit()
    path = f"/api/searches/{s.id}"
    assert client.patch(path, json={"name": "n", "direct_url": s.direct_url}).status_code == 200
    r = client.patch(path, json={"name": "m", "direct_url": "file:///etc/passwd"})
    assert r.status_code == 422
    test_db.expire_all()
    assert s.name == "n"
    assert client.patch(path, json={"direct_url": None}).status_code == 200


# ── Export and logs ──────────────────────────────────────────────────────────

def test_the_export_hides_a_login_inside_an_address(client, test_db):
    from backend.models.db import Account
    owner = test_db.query(Account).filter(Account.role == "owner").first()
    test_db.add_all([Setting(key="proxy_url", value="http://scraper:hunter2@proxy.example:3128"),
                     Setting(key="ollama_base_url", value="http://host.docker.internal:11434")])
    test_db.commit()
    r = client.get(f"/api/accounts/{owner.id}/export")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    settings = {s["key"]: s["value"] for s in json.loads(z.read("settings.json"))}
    assert settings["proxy_url"] == "http://••••@proxy.example:3128"
    assert settings["ollama_base_url"] == "http://host.docker.internal:11434"
    assert all(b"hunter2" not in z.read(n) for n in z.namelist())


def test_the_access_log_has_no_query_string():
    import backend.main  # noqa: F401  installs the filter
    lines = []

    class _Keep(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())

    log = logging.getLogger("uvicorn.access")
    keep, level = _Keep(), log.level
    log.addHandler(keep)
    log.setLevel(logging.INFO)
    try:
        for target in ("/api/resumes/1/pdf?link=TOKEN", "/api/gmail/callback?code=CODE&state=S", "/health"):
            log.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5", "GET", target, "1.1", 200)
        log.info("another message %s", "kept?as=is")
    finally:
        log.removeHandler(keep)
        log.setLevel(level)
    assert lines == ['127.0.0.1:5 - "GET /api/resumes/1/pdf HTTP/1.1" 200',
                     '127.0.0.1:5 - "GET /api/gmail/callback HTTP/1.1" 200',
                     '127.0.0.1:5 - "GET /health HTTP/1.1" 200', "another message kept?as=is"]


# ── Secrets from files ───────────────────────────────────────────────────────

def test_a_secret_comes_from_its_file_else_from_the_variable(monkeypatch, tmp_path):
    f = tmp_path / "key"
    f.write_text("from-file\n")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY_FILE", raising=False)
    assert read_secret("OPENAI_API_KEY") == "" and read_secret("OPENAI_API_KEY", "d") == "d"
    monkeypatch.setenv("OPENAI_API_KEY", "from-env")
    assert read_secret("OPENAI_API_KEY") == "from-env"
    monkeypatch.setenv("OPENAI_API_KEY_FILE", str(f))
    assert read_secret("OPENAI_API_KEY") == "from-file"
    f.write_text("rotated")
    assert read_secret("OPENAI_API_KEY") == "rotated"


@pytest.mark.parametrize("content", [None, "", " \n", b"\xff\xfe\x00"])
def test_a_named_file_that_gives_nothing_is_an_error_without_its_path(monkeypatch, tmp_path, content):
    f = tmp_path / "private-path"
    if content is not None:
        f.write_bytes(content if isinstance(content, bytes) else content.encode())
    monkeypatch.setenv("OPENAI_API_KEY", "from-env")
    monkeypatch.setenv("OPENAI_API_KEY_FILE", str(f))
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY_FILE") as e:
        read_secret("OPENAI_API_KEY")
    assert "private-path" not in str(e.value) and "from-env" not in str(e.value)


@pytest.mark.parametrize("name", ["ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "OPENCODE_API_KEY"])
def test_the_llm_keys_can_be_files_and_a_member_on_its_own_models_gets_none(test_db, monkeypatch, tmp_path, name):
    from backend.analyzer import llm_client
    from backend.api import routes_llm
    from backend.accounts.settings import PROVIDER_KEY_SETTINGS
    f = tmp_path / "key"
    f.write_text("sk-file")
    monkeypatch.setenv(f"{name}_FILE", str(f))
    provider = next(p for p, k in PROVIDER_KEY_SETTINGS.items() if k.upper() == name)
    assert llm_client._env_key(name) == "sk-file"
    assert routes_llm._resolve_key(test_db, provider) == "sk-file"
    monkeypatch.setattr(llm_client, "_own_login_account", lambda: "a member")
    monkeypatch.setattr("backend.accounts.credentials.own_login_account", lambda db: "a member")
    assert llm_client._env_key(name) == "" and routes_llm._resolve_key(test_db, provider) == ""


@pytest.mark.asyncio
async def test_the_claude_code_token_can_be_a_file(test_db, monkeypatch, tmp_path):
    from backend.analyzer import llm_client
    f = tmp_path / "token"
    f.write_text("oat-file")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN_FILE", str(f))
    seen = {}

    async def complete(*a, **k):
        seen.update(k)
        return {}
    monkeypatch.setattr(llm_client.runner_client, "complete", complete)
    await llm_client._call_claude_code("p", "s", "m", 10)
    assert seen["claude_token"] == "oat-file"
