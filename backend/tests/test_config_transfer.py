"""Configuration export and import (backend/api/routes_config.py)."""
import json
import pathlib
import re

import pytest

from backend.accounts.context import use_account
from backend.api import routes_config as C
from backend.models.db import Account, Persona, Search, SectionPolicy, Setting
from backend.seed import DEFAULT_SETTINGS, RUNTIME_SETTING_KEYS
from backend.tests.r4_support import client  # noqa: F401 (fixture)

ALLOWED = set(C.SETTING_KEYS) | set(C.PROMPT_KEYS)
SENTINEL = "SENTINEL-9f3b"


def _put(db, key, value, account_id=None):
    row = db.query(Setting).filter(Setting.key == key, Setting.account_id == account_id).first()
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value, account_id=account_id))
    db.commit()


def _search(db, name="Backend", **kw):
    s = Search(**{"name": name, "search_mode": "keyword", "search_term": "backend engineer", "sources": ["indeed"], **kw})
    db.add(s)
    db.commit()
    return s


def _export(client, query=""):
    r = client.get(f"/api/config/export{query}")
    assert r.status_code == 200, r.text
    return r.json()


def _import(client, document, **body):
    return client.post("/api/config/import", json={"document": document, **body})


def _doc(searches=(), settings=()):
    return {"format": "jobnavigator-config", "version": 1, "searches": list(searches), "settings": list(settings)}


# ── export ───────────────────────────────────────────────────────────────────

def test_no_sensitive_setting_reaches_the_export(client, test_db):
    for key in (set(DEFAULT_SETTINGS) | RUNTIME_SETTING_KEYS) - ALLOWED - {"dashboard_api_key"}:
        _put(test_db, key, f"{SENTINEL}-{key}")
    test_db.add(Persona(contact={"email": SENTINEL}, resume_content={"summary": SENTINEL}))
    test_db.commit()
    for query in ("", "?include_prompts=true"):
        assert SENTINEL not in client.get(f"/api/config/export{query}").text


def test_the_list_holds_nothing_that_looks_sensitive():
    """A key added to the list later has to pass this too."""
    from backend.api import routes_settings as R
    bad = re.compile(r"key|token|secret|password|email$|_email_|chat|proxy|url|cookie|session|senders|webhook|resume_id")
    for key in ALLOWED:
        assert key in DEFAULT_SETTINGS and not bad.search(key), key
        assert not R._is_secret(key) and not R._is_owner_personal(key) and key not in R._HIDDEN_KEYS | R._MASKED_URL_KEYS


def test_prompts_only_on_request(client, test_db):
    _put(test_db, "scoring_rubric", "I left Acme because of Bob")
    assert "Bob" not in json.dumps(_export(client))
    assert {s["key"]: s["value"] for s in _export(client, "?include_prompts=true")["settings"]}["scoring_rubric"].endswith("Bob")


def test_export_shape_and_groups(client, test_db):
    _search(test_db, search_terms=[{"term": "sre", "enabled": True}, {"term": "devops, senior", "enabled": False}],
            search_term="sre", job_types=["fulltime", "contract"], run_interval_minutes=720, group_budget=40, category="Core")
    _search(test_db, "Extension", search_mode="extension")
    _search(test_db, "Careers", search_mode="linkedin_personal",
            direct_url="https://dana:hunter2@jobs.example.com/?q=dev&access_token=zzz")
    _put(test_db, "scrape_interval_minutes", "45")
    r = client.get("/api/config/export")
    assert "attachment" in r.headers["content-disposition"] and "hunter2" not in r.text and "zzz" not in r.text
    data = r.json()
    assert (data["format"], data["version"]) == ("jobnavigator-config", 1)
    group = next(s for s in data["searches"] if s["name"] == "Backend")
    assert group["search_terms"][1] == {"term": "devops, senior", "enabled": False}
    assert (group["run_interval_minutes"], group["group_budget"], group["category"]) == (720, 40, "Core")
    assert not {"id", "account_id", "last_run_at", "created_at"} & set(group)
    assert [s["name"] for s in data["searches"]] == ["Backend", "Careers"]
    assert {s["key"]: s["value"] for s in data["settings"]}["scrape_interval_minutes"] == 45


# ── preview ──────────────────────────────────────────────────────────────────

def test_a_file_reads_back_as_the_same(client, test_db):
    _search(test_db, hours_old=None, results_wanted=None, search_term="sre", search_terms=[{"term": "sre", "enabled": True}])
    _put(test_db, "title_exclude_global", json.dumps(["intern"]))
    out = _import(client, _export(client, "?include_prompts=true")).json()
    assert out["dry_run"] is True
    assert [s["status"] for s in out["searches"]] == ["same"], out["searches"][0]
    assert {s["status"] for s in out["settings"]} == {"same"}, [s for s in out["settings"] if s["status"] != "same"]


def test_preview_changes_nothing_and_shows_old_and_new(client, test_db):
    _search(test_db)
    _put(test_db, "scrape_interval_minutes", "60")
    doc = _doc([{"name": "Backend", "search_term": "backend engineer", "sources": ["indeed"], "hours_old": 72},
                {"name": "New one", "search_term": "sre"},
                {"name": "Bad", "search_mode": "telepathy"}, "nonsense", {"search_term": "x"}],
               [{"key": "scrape_interval_minutes", "value": 30}, {"key": "digest_cron", "value": "not a cron"},
                {"key": "anthropic_api_key", "value": "sk-x"}, {"key": "scoring_default_depth", "value": "deep"}, 7])
    out = _import(client, doc).json()
    assert [s["status"] for s in out["searches"]] == ["changed", "added", "invalid", "invalid", "invalid"]
    assert out["searches"][0]["changes"] == [{"field": "hours_old", "old": 24, "new": 72}]
    assert out["searches"][0]["new_name"] == "Backend (imported)" and out["searches"][1]["new_name"] == "New one"
    assert "telepathy" in out["searches"][2]["errors"][0]
    first = out["settings"][0]
    assert (first["status"], first["old"], first["new"], first["editable"]) == ("changed", 60, 30, True)
    assert [s["status"] for s in out["settings"]] == ["changed"] + ["invalid"] * 4
    test_db.expire_all()
    assert test_db.query(Search).count() == 1 and client.get("/api/settings").json()["scrape_interval_minutes"] == 60


@pytest.mark.parametrize("document,word", [
    (None, "not a JobNavigator"), ([], "not a JobNavigator"), ({"format": "jobnavigator-resumes"}, "not a JobNavigator"),
    ({"format": "jobnavigator-config", "version": 2}, "version 2"), ({"format": "jobnavigator-config", "version": True}, "version"),
    ({"format": "jobnavigator-config", "version": 1, "searches": {}, "settings": 3}, "lists"),
    ({"format": "jobnavigator-config", "version": 1, "searches": [{}] * 201}, "201"),
    ({"format": "jobnavigator-config", "version": 1, "settings": ["x" * 3_000_000]}, "too large"),
])
def test_a_wrong_file_is_refused_in_words(client, document, word):
    r = _import(client, document)
    assert r.status_code == 400 and word in r.json()["detail"]


@pytest.mark.parametrize("field,value", [
    ("title_include_keywords", [{"a": 1}]), ("company_filter", ["x"] * 2001), ("hours_old", -1), ("hours_old", 10 ** 12),
    ("name", "x" * 201), ("search_term", "a\x00b"), ("auto_scoring_depth", "always"), ("sources", ["nowhere"]),
    ("direct_url", "http://169.254.169.254/"), ("search_terms", [{"term": "x" * 300}]), ("country", "Atlantis"),
    ("is_remote", "perhaps"), ("max_pages", "many"),
])
def test_a_search_that_would_not_save_is_invalid(client, test_db, field, value):
    doc = _doc([{"name": "S", "search_term": "x", field: value}])
    entry = _import(client, doc).json()["searches"][0]
    assert entry["status"] == "invalid" and entry["errors"][0]
    r = _import(client, doc, dry_run=False, apply={"searches": [0]})
    assert r.status_code == 422 and test_db.query(Search).count() == 0


@pytest.mark.parametrize("key,value", [
    ("title_exclude_global", "intern"), ("title_exclude_global", [1]), ("job_countries_allowed", ["Norway"]),
    ("cover_letter_voice_presets", ["warm"]), ("cover_letter_voice_presets", [{"id": 1}]), ("scoring_rubric", {"a": 1}),
    ("scrape_interval_minutes", -5), ("scrape_interval_minutes", None), ("resume_template", "../../etc"),
    ("scoring_rubric", "x" * 60_000), ("scoring_candidate_context", "maybe"),
])
def test_a_setting_that_would_not_save_is_invalid(client, key, value):
    entry = _import(client, _doc((), [{"key": key, "value": value}])).json()["settings"][0]
    assert entry["status"] == "invalid" and entry["error"]


# ── apply ────────────────────────────────────────────────────────────────────

def test_apply_takes_only_what_was_picked(client, test_db):
    mine = _search(test_db, active=True)
    before = {c.key: getattr(mine, c.key) for c in Search.__mapper__.column_attrs}
    doc = _doc([{"name": "Backend", "search_term": "sre", "active": True, "hours_old": None},
                {"name": "Backend", "search_terms": [{"term": "a", "enabled": True}, {"term": "b", "enabled": False}], "active": True},
                {"name": "Not picked", "search_term": "z"}],
               [{"key": "scrape_interval_minutes", "value": 30}, {"key": "scoring_default_depth", "value": "full"}])
    r = _import(client, doc, dry_run=False, apply={"searches": [0, 1, 1], "settings": ["scoring_default_depth"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert [s["name"] for s in out["created"]] == ["Backend (imported)", "Backend (imported 2)"]
    assert out["updated"] == ["scoring_default_depth"]
    test_db.expire_all()
    assert {c.key: getattr(mine, c.key) for c in Search.__mapper__.column_attrs} == before
    new = {s.name: s for s in test_db.query(Search) if s.id != mine.id}
    assert len(new) == 2 and not any(s.active for s in new.values())
    assert new["Backend (imported)"].hours_old is None and new["Backend (imported 2)"].search_term == "a"
    settings = client.get("/api/settings").json()
    assert settings["scoring_default_depth"] == "full" and settings.get("scrape_interval_minutes") != 30


def test_same_entries_are_left_alone(client, test_db):
    _search(test_db)
    doc = _export(client)
    out = _import(client, doc, dry_run=False, apply={"searches": [0], "settings": [s["key"] for s in doc["settings"]]}).json()
    assert out["created"] == [] and out["updated"] == [] and test_db.query(Search).count() == 1


def test_one_bad_pick_stops_everything(client, test_db):
    doc = _doc([{"name": "Fine", "search_term": "x"}, {"name": "Bad", "search_mode": "nope"}],
               [{"key": "scoring_default_depth", "value": "full"}, {"key": "digest_cron", "value": "x"}])
    for apply in ({"searches": [0, 1]}, {"searches": [0], "settings": ["digest_cron"]}, {"searches": [5]}, {"searches": ["0"]},
                  {"searches": [0], "settings": ["proxy_url"]}, {}, {"searches": 0}, {"searches": [-1]}):
        assert _import(client, doc, dry_run=False, apply=apply).status_code == 422, apply
    assert test_db.query(Search).count() == 0


def test_a_failure_halfway_leaves_nothing(client, test_db, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr("backend.api.routes_settings.update_settings", broken)
    doc = _doc([{"name": "Fine", "search_term": "x"}], [{"key": "scoring_default_depth", "value": "full"}])
    assert _import(client, doc, dry_run=False, apply={"searches": [0], "settings": ["scoring_default_depth"]}).status_code == 500
    assert test_db.query(Search).count() == 0


def test_a_paid_search_and_a_left_out_key(client, test_db):
    doc = _doc([{"name": "Page", "search_mode": "linkedin_personal", "direct_url": "https://x.example/?token=***"},
                {"name": "S", "search_term": "x", "from_the_future": 1}])
    out = _import(client, doc).json()["searches"]
    assert "address" in out[0]["warnings"][0] and "from_the_future" in out[1]["warnings"][0]
    assert {s["status"] for s in out} == {"added"}


def test_a_member_writes_only_its_own_sections(test_db):
    member = Account(name="B", role="member")
    test_db.add(member)
    test_db.commit()
    _put(test_db, "scoring_default_depth", "light")
    doc = _doc([{"name": "Theirs", "search_term": "x"}], [
        {"key": "scoring_default_depth", "value": "full"},        # inherited from the owner
        {"key": "backup_cron", "value": "0 5 * * *"},             # the owner's only
        {"key": "title_exclude_global", "value": ["intern"]}])    # its own
    with use_account(member.id):
        out = C.import_config(C.ConfigImport(document=doc), db=test_db)
        assert [s["editable"] for s in out["settings"]] == [False, False, True]
        assert out["settings"][0]["error"] == C.MANAGED
        with pytest.raises(C.HTTPException) as e:
            C.import_config(C.ConfigImport(document=doc, dry_run=False, apply={
                "searches": [0], "settings": ["title_exclude_global", "scoring_default_depth"]}), db=test_db)
        assert e.value.status_code == 403 and test_db.query(Search).count() == 0
        C.import_config(C.ConfigImport(document=doc, dry_run=False, apply={
            "searches": [0], "settings": ["title_exclude_global"]}), db=test_db)
        assert test_db.query(Search).one().account_id == member.id
        test_db.add(SectionPolicy(account_id=member.id, section="scoring", mode="own"))
        test_db.commit()
        assert C.import_config(C.ConfigImport(document=doc), db=test_db)["settings"][0]["editable"] is True
    assert test_db.query(Search).count() == 0      # the owner sees none of it
    rows = {(s.key, s.account_id): s.value for s in test_db.query(Setting)}
    assert rows[("title_exclude_global", member.id)] == '["intern"]' and rows[("scoring_default_depth", None)] == "light"


def test_the_screen_names_every_setting():
    labels = pathlib.Path(__file__).resolve().parents[2] / "frontend/src/screens/configLabels.js"
    if not labels.exists():
        pytest.skip("the frontend is not mounted here")
    named = set(re.findall(r"^\s+([a-z0-9_]+):", labels.read_text(encoding="utf-8"), re.M))
    assert ALLOWED <= named, ALLOWED - named
    assert set(C.SEARCH_FIELDS) - {"name", "active"} <= named, set(C.SEARCH_FIELDS) - named
