"""GET /api/companies/export and POST /api/companies/import (backend/company_transfer.py)."""
import pytest

from backend import company_transfer as T
from backend.accounts.context import use_account
from backend.models.db import Account, Company, Setting

URL = "https://boards.greenhouse.io/examplecorp"


@pytest.fixture
def api(api_client, test_db, monkeypatch):
    test_db.add(Setting(key="dashboard_api_key", value=""))
    test_db.commit()

    def no_lookup(*_a, **_k):
        raise AssertionError("an import must start nothing")
    monkeypatch.setattr("backend.api.routes_companies._fire_h1b_async", no_lookup)
    return api_client


def _doc(*companies, **kw):
    return {"format": T.FORMAT, "version": T.VERSION, "companies": list(companies), **kw}


def _import(api, document, dry_run=False):
    return api.post("/api/companies/import", json={"document": document, "dry_run": dry_run})


def _track(db, name, **kw):
    c = Company(name=name, **kw)
    db.add(c)
    db.commit()
    return c


def test_export_holds_the_scrape_settings_and_nothing_personal(api, test_db):
    _track(test_db, "Example Corp", tier=1, scrape_urls=["https://user:hunter2@jobs.example.com/x"], aliases=["ExCo"],
           title_include_expr="Network AND Engineer", title_exclude_keywords=["intern"], max_pages=7,
           scrape_interval_minutes=120, wait_for_selector=".job", notes="private note", h1b_slug="slug",
           selected_resume_ids=["persona"], auto_scoring_depth="full")
    r = api.get("/api/companies/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    body = r.json()
    assert (body["format"], body["version"]) == ("jobnavigator-companies", 1)
    assert body["companies"] == [{
        "name": "Example Corp", "aliases": ["ExCo"], "tier": 1, "scrape_urls": ["https://jobs.example.com/x"],
        "title_include_expr": "Network AND Engineer", "title_exclude_keywords": ["intern"], "max_pages": 7,
        "scrape_interval_minutes": 120, "wait_for_selector": ".job"}]
    assert not any(w in r.text for w in ("private note", "hunter2", "persona", "full"))


def test_export_by_tier(api, test_db):
    for name, tier in (("A", 1), ("B", 2), ("U", None)):
        _track(test_db, name, tier=tier)
    names = lambda q: [c["name"] for c in api.get(f"/api/companies/export{q}").json()["companies"]]
    assert names("") == ["A", "B", "U"] and names("?tiers=2") == ["B"] and names("?tiers=1,none") == ["A", "U"]
    assert api.get("/api/companies/export?tiers=9").status_code == 422
    assert api.get("/api/companies/export?tiers=").status_code == 422


def test_a_file_comes_back_as_paused_companies(api, test_db):
    _track(test_db, "Example Corp", tier=1, scrape_urls=[URL], title_exclude_keywords=["intern"], max_pages=7, active=True)
    document = api.get("/api/companies/export").json()
    test_db.query(Company).delete()
    test_db.commit()
    preview = _import(api, document, dry_run=True).json()
    assert (preview["created"], preview["counts"]) == (0, {"add": 1, "skip": 0, "invalid": 0})
    assert test_db.query(Company).count() == 0
    done = _import(api, document).json()
    assert done["created"] == 1 and done["companies"] == preview["companies"]
    c = test_db.query(Company).one()
    assert (c.name, c.active, c.auto_scoring_depth, c.scrape_urls, c.title_exclude_keywords, c.max_pages, c.notes) == (
        "Example Corp", False, "off", [URL], ["intern"], 7, None)


def test_what_is_there_already_is_skipped_and_unchanged(api, test_db):
    _track(test_db, "Example Corp", tier=1, aliases=["ExCo"], notes="mine", active=True)
    r = _import(api, _doc({"name": "example corp", "tier": 3}, {"name": "EXCO"}, {"name": "New Co", "active": True},
                          {"name": "new co"}, {"name": "Other", "aliases": ["New Co"]})).json()
    assert [(c["name"], c["action"]) for c in r["companies"]] == [
        ("example corp", "skip"), ("EXCO", "skip"), ("New Co", "add"), ("new co", "skip"), ("Other", "skip")]
    assert "already" in r["companies"][0]["reason"] and "new co" in r["companies"][4]["reason"]
    test_db.expire_all()
    old = test_db.query(Company).filter_by(name="Example Corp").one()
    assert (old.tier, old.notes, old.active) == (1, "mine", True)
    assert test_db.query(Company).filter_by(name="New Co").one().active is False       # whatever the file says


@pytest.mark.parametrize("row,said", [
    ({}, "name is missing"), ("x", "not a company"), ({"name": 7}, "The name"), ({"name": "a\x00b"}, "text of at most"),
    ({"name": "X", "scrape_urls": ["http://169.254.169.254/latest"]}, "private or local"),
    ({"name": "X", "scrape_urls": ["file:///etc/passwd"]}, "http"),
    ({"name": "X", "scrape_urls": ["http://runner-manager:8000/"]}, "private or local"),
    ({"name": "X", "scrape_urls": "https://a.example/"}, "list"),
    ({"name": "X", "tier": 4}, "tier"), ({"name": "X", "tier": True}, "tier"), ({"name": "X", "max_pages": 500}, "Pages"),
    ({"name": "X", "scrape_interval_minutes": 0}, "interval"), ({"name": "X", "aliases": [1]}, "Aliases")])
def test_an_entry_that_cannot_be_used_says_why_and_the_others_are_added(api, test_db, row, said):
    r = _import(api, _doc(row, {"name": "Good", "scrape_urls": [URL]})).json()
    assert r["counts"] == {"add": 1, "skip": 0, "invalid": 1} and said in r["companies"][0]["reason"]
    assert [c.name for c in test_db.query(Company)] == ["Good"]


@pytest.mark.parametrize("document,said", [
    (None, "not a JobNavigator company list"), ({"companies": []}, "not a JobNavigator company list"),
    (_doc(), "no companies"), (_doc({"name": "x"}, version=2), "version 2"),
    (_doc(*[{"name": f"c{i}"} for i in range(201)]), "201 companies, 200 at most")])
def test_a_file_that_is_no_list_is_refused_whole(api, test_db, document, said):
    r = _import(api, document)
    assert r.status_code == 400 and said in r.json()["detail"] and test_db.query(Company).count() == 0


def test_200_companies_go_through_and_201_do_not_export(api, test_db):
    assert _import(api, _doc(*[{"name": f"c{i}"} for i in range(200)])).json()["created"] == 200
    assert api.get("/api/companies/export").status_code == 200
    _track(test_db, "one more", tier=1)
    r = api.get("/api/companies/export")
    assert r.status_code == 400 and "Pick a tier" in r.json()["detail"]
    assert api.get("/api/companies/export?tiers=1").status_code == 200


def test_accounts_stay_apart(test_db):
    owner = test_db.query(Account).filter(Account.role == "owner").one()
    member = Account(name="Partner", role="member")
    test_db.add(member)
    test_db.commit()
    a, b = owner.id, member.id
    with use_account(a):
        _track(test_db, "Owners Co", scrape_urls=[URL])
    with use_account(b):
        assert T.import_document(test_db, _doc({"name": "Owners Co"}), dry_run=False)["counts"]["add"] == 1
        test_db.commit()
        assert test_db.query(Company).one().account_id == b
