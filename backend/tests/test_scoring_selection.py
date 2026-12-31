"""Which résumés and which depth a job gets: the company, the searches that found it, the default;
the limit on one automatic pass; and what each run's model calls cost."""
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

import backend.job_monitor as jm
from backend.accounts.context import unscoped, use_account
from backend.analyzer import cv_scorer as cs
from backend.models.db import Account, Company, Job, JobRun, JobSighting, LlmCallLog, Resume, Search
from backend.scraper._shared.sightings import Seen, note_sightings
from backend.tests.r4_support import ACT_AS, client, make_job, make_persona, make_resume, make_search, set_setting  # noqa: F401
from backend.tests.test_scoring_integrity import JD, _full, _light, _resume, _row, llm  # noqa: F401


@pytest.fixture
def cvs(test_db):
    """Three résumés, A the default, and a Persona with content."""
    rows = {n: make_resume(test_db, name=n, json_data=_resume(f"Résumé {n} text.")) for n in "ABC"}
    set_setting(test_db, "default_resume_id", str(rows["A"].id))
    make_persona(test_db).resume_content = _resume("Persona text.")
    test_db.commit()
    return rows


def _search(db, name="S", depth="off", picks=None, **kw):
    s = make_search(db, name=name, auto_scoring_depth=depth)
    s.selected_resume_ids = picks and [str(getattr(p, "id", p)) for p in picks]
    db.commit()
    return s


def _company(db, name="Acme", depth="off", picks=()):
    c = Company(name=name, auto_scoring_depth=depth, selected_resume_ids=[str(p.id) for p in picks])
    db.add(c)
    db.commit()
    return c


def _saw(db, job, *searches, kept=True, minutes=0):
    for i, s in enumerate(searches):
        db.add(JobSighting(job_id=job.id, search_id=s.id, origin_key=uuid.uuid4().hex, kept=kept,
                           first_seen_at=datetime.now(timezone.utc) + timedelta(minutes=minutes + i)))
    db.commit()


def _names(db, job):
    return cs.resolve_score_resume_names(db, job=job)


# ── Which résumés ────────────────────────────────────────────────────────────

def test_the_company_then_the_search_then_the_default(test_db, cvs):
    job = make_job(test_db, company="Acme", description=JD)
    assert _names(test_db, job) == ["A"]
    s = _search(test_db, picks=[cvs["B"], "persona"])
    job.search_id = s.id
    test_db.commit()
    assert _names(test_db, job) == ["B", "Persona"]
    company = _company(test_db, picks=[cvs["C"]])
    assert _names(test_db, job) == ["C"]
    company.selected_resume_ids = []
    test_db.commit()
    assert _names(test_db, job) == ["B", "Persona"]
    assert cs.resolve_score_resume_names(test_db, job=job, cv_ids=[str(cvs["A"].id)]) == ["A"]      # named by the user
    assert cs.resolve_score_resume_names(test_db) == ["A"]


@pytest.mark.parametrize("picks", [None, [], ["gone"]])
def test_a_search_without_a_usable_selection_leaves_the_default(test_db, cvs, picks):
    s = _search(test_db, picks=[str(uuid.uuid4())] if picks == ["gone"] else picks)
    assert _names(test_db, make_job(test_db, search_id=s.id, description=JD)) == ["A"]


def test_a_deleted_resume_is_ignored_and_a_tailored_copy_is_no_base(test_db, cvs):
    copy = make_resume(test_db, name="Copy", is_base=False, json_data=_resume())
    s = _search(test_db, picks=[cvs["B"], cvs["C"], copy])
    job = make_job(test_db, search_id=s.id, description=JD)
    test_db.delete(cvs["B"])
    test_db.commit()
    assert _names(test_db, job) == ["C"]


def test_of_several_finders_the_deepest_decides(test_db, cvs):
    job = make_job(test_db, company="Acme", description=JD)
    off, light, full = (_search(test_db, d, d, [cvs[n]]) for d, n in (("off", "A"), ("light", "B"), ("full", "C")))
    job.search_id = off.id
    test_db.commit()
    _saw(test_db, job, light)
    assert _names(test_db, job) == ["B"]
    _saw(test_db, job, full, minutes=5)
    assert _names(test_db, job) == ["C"]
    full.selected_resume_ids = None         # the deepest one uses the default: not a lighter one's choice
    test_db.commit()
    assert _names(test_db, job) == ["A"]
    second = _search(test_db, "second full", "full", [cvs["B"]])
    _saw(test_db, job, second, minutes=9)       # as deep, and it does have one
    assert _names(test_db, job) == ["B"]


def test_a_search_whose_filters_dropped_the_job_did_not_find_it(test_db, cvs):
    job, s = make_job(test_db, description=JD), _search(test_db, depth="full", picks=[cvs["B"]])
    _saw(test_db, job, s, kept=False)
    assert cs.finders_of(test_db, [job]) == {job.id: []} and _names(test_db, job) == ["A"]
    _saw(test_db, job, s, kept=None)            # its filters never ran on the job: no reason to spend money
    assert _names(test_db, job) == ["A"]
    _saw(test_db, job, s, kept=True)
    assert _names(test_db, job) == ["B"]


# ── What a pass takes ────────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("depths, scored", [
    (("off", "light"), "light"), (("off", "full"), "full"), (("light", "full"), "full"), (("full", "light"), "full"),
    (("off", "off"), None), ((None, "light"), "light")])
async def test_any_finder_that_scores_makes_the_job_due(test_db, cvs, llm, depths, scored):  # noqa: F811
    first, second = (_search(test_db, str(i), d, [cvs[n]]) if d else None for i, (d, n) in enumerate(zip(depths, "BC")))
    job = make_job(test_db, company="Acme", description=JD, search_id=first and first.id)
    _saw(test_db, job, second)
    name = "C" if depths[1] == scored and depths[0] != scored else "B"
    llm.replies.append(_full({name: 40}) if scored == "full" else _light(**{name: 40}))
    await cs.analyze_unscored_jobs(status="new")
    await cs.analyze_unscored_jobs(status="new")         # never a second time
    row = _row(test_db, job)
    if scored is None:
        assert not llm.calls and row.cv_scores in (None, {})
    else:
        assert len(llm.calls) == 1 and row.cv_scores == {str(cvs[name].id): 40}
        assert row.score_meta[str(cvs[name].id)]["run_depth"] == scored


@pytest.mark.asyncio
async def test_a_scored_or_dropped_job_is_not_taken_when_another_search_finds_it(test_db, cvs, llm):  # noqa: F811
    s = _search(test_db, depth="full")
    done, dropped = make_job(test_db, title="Done", description=JD), make_job(test_db, title="Dropped", description=JD)
    done.cv_scores = {str(cvs["A"].id): 12}
    test_db.commit()
    _saw(test_db, done, s)
    _saw(test_db, dropped, s, kept=False)
    assert cs.pass_due(0) is False
    await cs.analyze_unscored_jobs(status="new")
    assert not llm.calls and _row(test_db, done).cv_scores == {str(cvs["A"].id): 12}


@pytest.mark.asyncio
async def test_the_companys_depth_and_resumes_come_first(test_db, cvs, llm):  # noqa: F811
    _company(test_db, "Acme", "light", [cvs["C"]])
    job = make_job(test_db, company="acme ", description=JD, search_id=_search(test_db, depth="full", picks=[cvs["B"]]).id)
    llm.replies.append(_light(C=40))
    await cs.analyze_unscored_jobs(status="new")
    assert _row(test_db, job).score_meta[str(cvs["C"].id)]["run_depth"] == "light"


def test_a_pass_is_due_when_a_scoring_search_sees_a_job_another_one_brought(test_db, cvs):
    off, light = _search(test_db, "off"), _search(test_db, "light", "light")
    make_job(test_db, description=JD, search_id=off.id, external_id="x1")
    assert cs.pass_due(0) is False and cs.pass_due(1) is True
    note_sightings(test_db, [Seen("x1", "jobspy_indeed", "a", kept=False), Seen("x1", "jobspy_indeed", "b", kept=False)], light)
    test_db.commit()
    assert cs.pass_due(0) is False and {r.kept for r in test_db.query(JobSighting)} == {False}
    note_sightings(test_db, [Seen("x1", "jobspy_indeed", "a", kept=True)], light)       # the filters were changed since
    test_db.commit()
    assert cs.pass_due(0) is True


def test_the_finders_of_many_jobs_cost_two_queries(test_db, cvs):
    from sqlalchemy import event
    s = [_search(test_db, str(i), "light", [cvs["B"]]) for i in range(4)]
    jobs = [make_job(test_db, title=f"J{i}", description=JD, search_id=s[i % 4].id) for i in range(12)]
    for i, j in enumerate(jobs):
        _saw(test_db, j, s[(i + 1) % 4], s[(i + 2) % 4])
    jobs = test_db.query(Job).all()
    seen = []
    engine = test_db.get_bind()

    def count(conn, cursor, statement, *a):
        seen.append(statement)
    event.listen(engine, "before_cursor_execute", count)
    try:
        found = cs.finders_of(test_db, jobs)
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert len(seen) == 2 and all(len(v) == 3 for v in found.values()) and cs.finders_of(test_db, []) == {}


@pytest.mark.asyncio
async def test_another_accounts_search_and_resumes_never_count(test_db, cvs, llm):  # noqa: F811
    member = Account(name="Partner", role="member", color="#2e9e6b")
    test_db.add(member)
    test_db.commit()
    with use_account(member.id):
        theirs = make_resume(test_db, name="Theirs", json_data=_resume("Their text."))
        foreign = _search(test_db, "Theirs", "full", [theirs])
    s = _search(test_db, "Mine", "light", [theirs])         # an id that slipped in finds nothing
    job, other = make_job(test_db, description=JD, search_id=s.id), make_job(test_db, title="Other", description=JD)
    _saw(test_db, other, foreign)
    assert _names(test_db, job) == ["A"]
    llm.replies.append(_light(A=40))
    await cs.analyze_unscored_jobs(status="new")
    assert len(llm.calls) == 1 and "Their text" not in llm.calls[0]["all"] and not _row(test_db, other).cv_scores


# ── The limit ────────────────────────────────────────────────────────────────

def _many(db, n, **kw):
    s = _search(db, depth="light")
    now = datetime.now(timezone.utc)
    return [make_job(db, title=f"J{i}", description=JD, search_id=s.id, discovered_at=now - timedelta(hours=i), **kw) for i in range(n)]


@pytest.mark.asyncio
async def test_a_pass_scores_the_newest_up_to_the_limit_and_the_run_says_how_many_wait(test_db, cvs, llm):  # noqa: F811
    set_setting(test_db, "scoring_max_jobs_per_pass", "2")
    jobs = _many(test_db, 5)
    llm.replies += [_light(A=40)] * 5
    async with jm.tracked_run("search_run", "manual", scope_key="x") as run:
        await cs.analyze_unscored_jobs(status="new")
        await cs.analyze_unscored_jobs(status="new")        # the same run, after its companies: no more
        run.summary = "S - 5 seen"
        run_id = run.run_id
    assert len(llm.calls) == 2
    assert [bool(_row(test_db, j).cv_scores) for j in jobs] == [True, True, False, False, False]
    row = test_db.query(JobRun).filter(JobRun.id == run_id).one()
    assert row.result_summary == "S - 5 seen - 3 jobs wait for the next scoring pass"
    assert list(row.meta["scoring_waiting"].values()) == [3]
    assert cs.pass_due(0) is True          # so the next scrape goes on with them, new jobs or not
    async with jm.tracked_run("search_run", "manual", scope_key="x"):
        await cs.analyze_unscored_jobs(status="new")
    await cs.analyze_unscored_jobs(status="new")            # without a run the limit is per call
    assert len(llm.calls) == 5 and cs.pass_due(0) is False
    last = test_db.query(JobRun).filter(JobRun.id != run_id).one()
    assert last.result_summary == "1 job waits for the next scoring pass"


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["0", "", "x", "-3", None])
async def test_no_limit_by_default_or_with_a_value_that_cannot_be_read(test_db, cvs, llm, value):  # noqa: F811
    if value is not None:
        set_setting(test_db, "scoring_max_jobs_per_pass", value)
    _many(test_db, 23)
    llm.replies += [_light(A=40)] * 23
    async with jm.tracked_run("search_run", "manual", scope_key="x") as run:
        await cs.analyze_unscored_jobs(status="new")
        run.summary = "done"
    assert len(llm.calls) == 23
    row = test_db.query(JobRun).one()
    assert row.result_summary == "done" and row.meta is None


@pytest.mark.asyncio
async def test_a_job_that_keeps_failing_does_not_block_the_limit(test_db, cvs, llm):  # noqa: F811
    set_setting(test_db, "scoring_max_jobs_per_pass", "1")
    first, second = _many(test_db, 2)
    llm.replies += [RuntimeError("down")] * 4
    await cs.analyze_unscored_jobs(status="new")
    assert _row(test_db, first).score_error == "down"
    llm.replies[:] = [_light(A=40)]
    await cs.analyze_unscored_jobs(status="new")
    assert _row(test_db, second).cv_scores and not _row(test_db, first).cv_scores


@pytest.mark.asyncio
async def test_saved_jobs_have_a_limit_of_their_own_and_no_text_costs_nothing(test_db, cvs, llm):  # noqa: F811
    set_setting(test_db, "scoring_max_jobs_per_pass", "1")
    new = _many(test_db, 1)[0]
    saved = make_job(test_db, title="Saved", description=JD, saved=True, status="saved")
    empty = make_job(test_db, title="Empty", description=None, url=None, saved=True, status="saved",
                     discovered_at=datetime.now(timezone.utc) + timedelta(hours=1))
    llm.replies += [_light(A=40), _full({"A": 40})]
    async with jm.tracked_run("scrape_all", "manual", scope_key="x") as run:
        await cs.analyze_unscored_jobs(status="new")
        await cs.analyze_unscored_jobs(status="saved")
        run.summary = "done"
    assert _row(test_db, new).cv_scores and _row(test_db, saved).cv_scores
    assert _row(test_db, empty).cv_scores == {"_skipped": "no_text_available"}
    assert test_db.query(JobRun).one().result_summary == "done"


# ── What a run cost ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_a_runs_calls_carry_its_id_and_add_up_in_the_history(client, test_db, cvs, llm):  # noqa: F811
    set_setting(test_db, "llm_provider", "claude_api")
    set_setting(test_db, "llm_model", "claude-sonnet-5")
    job = make_job(test_db, description=JD)
    usage = {"input_tokens": 100_000, "output_tokens": 1000}
    llm.replies += [{"text": "junk", "usage": usage}, {"text": _light(A=40), "usage": usage}, {"text": _light(A=41), "usage": usage}]
    async with jm.tracked_run("analyze_job", "manual", scope_key="1") as run:
        await cs.score_single_job(str(job.id), depth="light")
    async with jm.tracked_run("email_check", "manual"):
        pass
    await cs.score_single_job(str(job.id), depth="light")       # after the run: not its cost
    test_db.expire_all()
    assert sorted(str(r.run_id) for r in test_db.query(LlmCallLog)) == sorted([str(run.run_id)] * 2 + ["None"])
    rows = {r["job_type"]: r for r in client.get("/api/monitor/history").json()}
    assert rows["analyze_job"]["llm"] == {"calls": 2, "cost_usd": pytest.approx(0.42)}
    assert rows["email_check"]["llm"] is None
    assert client.get(f"/api/monitor/run/{run.run_id}").json()["llm"]["calls"] == 2


def test_a_scheduled_run_shows_each_account_its_own_cost_and_its_own_waiting_jobs(client, test_db):  # noqa: F811
    owner = test_db.query(Account).filter(Account.role == "owner").one()
    member = Account(name="Partner", role="member", color="#2e9e6b", created_at=datetime.now(timezone.utc) - timedelta(days=2))
    test_db.add(member)
    test_db.commit()
    run_id, now = uuid.uuid4(), datetime.now(timezone.utc)
    test_db.add(JobRun(id=run_id, job_type="scrape_all", trigger="scheduler", status="completed", started_at=now, finished_at=now,
                       result_summary="all accounts", meta={"scoring_waiting": {str(owner.id): 7, str(member.id): 2}}))
    test_db.commit()
    with unscoped():
        for acc, cost, n in ((owner.id, 0.5, 3), (member.id, 0.01, 2)):
            for _ in range(n):
                test_db.add(LlmCallLog(account_id=acc, purpose="score_light", provider="claude_api", cost_usd=cost, run_id=run_id))
        test_db.commit()
    mine, = client.get("/api/monitor/history").json()
    assert mine["llm"] == {"calls": 3, "cost_usd": 1.5}
    client.cookies.clear()
    client.headers[ACT_AS] = str(member.id)
    for theirs in (client.get("/api/monitor/history").json()[0], client.get(f"/api/monitor/run/{run_id}").json()):
        assert theirs["llm"] == {"calls": 2, "cost_usd": 0.02}
        assert theirs["result_summary"].endswith(" - 2 jobs wait for the next scoring pass") and str(owner.id) not in json.dumps(theirs)


# ── The API and the copies ───────────────────────────────────────────────────

def _create(c, **kw):
    return c.post("/api/searches", json={"name": "S", "search_term": "x", **kw})


def test_a_search_takes_the_accounts_own_base_resumes_only(client, test_db, cvs):  # noqa: F811
    copy = make_resume(test_db, name="Copy", is_base=False)
    assert _create(client).json()["selected_resume_ids"] == []
    made = _create(client, name="Two", selected_resume_ids=[str(cvs["B"].id), "persona"])
    assert made.status_code == 200 and made.json()["selected_resume_ids"] == [str(cvs["B"].id), "persona"]
    before = test_db.query(Search).count()
    for bad in (str(copy.id), str(uuid.uuid4()), "nonsense"):
        r = _create(client, selected_resume_ids=[bad])
        assert r.status_code == 422 and r.json()["detail"] == "invalid_resume_ids", bad
        r = client.patch(f"/api/searches/{made.json()['id']}", json={"name": "Changed", "selected_resume_ids": [bad]})
        assert r.status_code == 422 and r.json()["detail"] == "invalid_resume_ids"
    for shape in ("persona", {"a": 1}, [1]):
        assert _create(client, selected_resume_ids=shape).status_code == 422
    test_db.expire_all()
    assert test_db.query(Search).count() == before
    row = test_db.query(Search).filter(Search.id == uuid.UUID(made.json()["id"])).one()
    assert row.name == "Two" and row.selected_resume_ids == [str(cvs["B"].id), "persona"]


def test_editing_a_search_drops_a_deleted_resume_and_null_goes_back(client, test_db, cvs):  # noqa: F811
    sid = _create(client, selected_resume_ids=[str(cvs["B"].id), str(cvs["C"].id)]).json()["id"]
    test_db.delete(cvs["B"])
    test_db.commit()
    kept = client.patch(f"/api/searches/{sid}", json={"selected_resume_ids": [str(cvs["B"].id), str(cvs["C"].id)]})
    assert kept.status_code == 200 and kept.json()["selected_resume_ids"] == [str(cvs["C"].id)]
    assert client.patch(f"/api/searches/{sid}", json={"name": "N"}).json()["selected_resume_ids"] == [str(cvs["C"].id)]
    assert client.patch(f"/api/searches/{sid}", json={"selected_resume_ids": None}).json()["selected_resume_ids"] == []
    test_db.expire_all()
    assert not test_db.query(Search).filter(Search.id == uuid.UUID(sid)).one().selected_resume_ids


def test_a_member_cannot_pick_the_owners_resume_and_a_clone_leaves_it_behind(client, test_db, cvs):  # noqa: F811
    mine = _create(client, name="Mine", selected_resume_ids=[str(cvs["B"].id), "persona"]).json()["id"]
    member = Account(name="Partner", role="member", color="#2e9e6b")
    test_db.add(member)
    test_db.commit()
    client.cookies.clear()
    client.headers[ACT_AS] = str(member.id)
    assert _create(client, selected_resume_ids=[str(cvs["B"].id)]).status_code == 422
    copy = client.post("/api/searches/clone", json={"source_id": mine})
    assert copy.status_code == 200 and copy.json()["selected_resume_ids"] == ["persona"]       # each account has its own


@pytest.mark.parametrize("items, kept", [(["resumes", "searches"], ["B", "persona"]), (["searches"], ["persona"])])
def test_a_copied_account_gets_its_own_copies_picked(client, test_db, cvs, items, kept):  # noqa: F811
    gone = str(uuid.uuid4())
    _search(test_db, "Picks", picks=[cvs["B"], "persona", gone])
    _search(test_db, "None")
    owner = test_db.query(Account).filter(Account.role == "owner").one()
    made = client.post("/api/accounts", json={"name": "New", "copy_from": {"account_id": str(owner.id), "items": items}})
    assert made.status_code == 201, made.text
    with unscoped():
        new = test_db.query(Account).filter(Account.name == "New").one().id
        names = {str(r.id): r.name for r in test_db.query(Resume).filter(Resume.account_id == new)}
        rows = {s.name: s.selected_resume_ids for s in test_db.query(Search).filter(Search.account_id == new)}
    assert [names.get(p, p) for p in rows["Picks"]] == kept and not rows["None"]


def test_the_configuration_file_names_no_resume(client, test_db, cvs):  # noqa: F811
    _create(client, name="Mine", selected_resume_ids=[str(cvs["B"].id)])
    document = client.get("/api/config/export").json()
    assert str(cvs["B"].id) not in json.dumps(document) and "selected_resume_ids" not in document["searches"][0]
    assert {"key": "scoring_max_jobs_per_pass", "value": 0} in document["settings"] or not any(
        s["key"] == "scoring_max_jobs_per_pass" for s in document["settings"])      # not seeded in this database
    document["searches"][0] |= {"name": "From a file", "selected_resume_ids": [str(uuid.uuid4())]}
    done = client.post("/api/config/import", json={"document": document, "dry_run": False, "apply": {"searches": [0]}})
    assert done.status_code == 200, done.text
    row = test_db.query(Search).filter(Search.name == "From a file").one()
    assert not row.selected_resume_ids


def test_the_limit_is_a_checked_scoring_setting(client, test_db):  # noqa: F811
    from backend.accounts.settings import section_of
    assert section_of("scoring_max_jobs_per_pass") == "scoring"
    assert client.patch("/api/settings", json={"scoring_max_jobs_per_pass": "25"}).status_code == 200
    assert str(client.get("/api/settings").json()["scoring_max_jobs_per_pass"]) == "25"
    for bad in ("-1", "many", True):
        assert client.patch("/api/settings", json={"scoring_max_jobs_per_pass": bad}).status_code in (400, 422)


# ── What is stored and what the prompt says ──────────────────────────────────

@pytest.mark.asyncio
async def test_the_stored_report_is_corrected_and_its_score_is_not(test_db, cvs, llm):  # noqa: F811
    make_persona(test_db).scoring_profile = {"certifications": [{"name": "Security+", "status": "in_progress"}],
                                             "clearance": {"level": "secret", "status": "eligible"}}
    test_db.commit()
    job = make_job(test_db, description=JD + "Active Secret clearance. Security+ required.")
    llm.replies.append(_full({"A": 80}, requirement_mapping=[
        {"requirement": "CompTIA Security+", "status": "met", "classification": "required", "evidence": "in progress"},
        {"requirement": "Active Secret clearance", "status": "met", "evidence": "eligible"},
        {"requirement": "Networks", "status": "met", "evidence": "Routed packets"}],
        hard_blockers=["No active clearance", {"text": "Onsite only", "evidence": "The posting says so", "kind": "location"}]))
    await cs.score_single_job(str(job.id), depth="full")
    row, key = _row(test_db, job), str(cvs["A"].id)
    report = row.scoring_report[key]
    assert row.cv_scores == {key: 80} and row.best_cv_score == 80 and sum(report["breakdown"].values()) == 80
    assert [(r["status"], r["matched"], "status_note" in r) for r in report["requirement_mapping"]] == [
        ("not_met", False, True), ("not_met", False, True), ("met", True, False)]
    assert report["hard_blockers"] == [{"text": "No active clearance", "evidence": None, "evidence_missing": True},
                                       {"text": "Onsite only", "evidence": "The posting says so", "kind": "location"}]
    assert any("2 requirement(s)" in n for n in row.score_meta[key]["notes"])


@pytest.mark.asyncio
async def test_with_the_persona_facts_off_nothing_is_corrected(test_db, cvs, llm):  # noqa: F811
    set_setting(test_db, "scoring_candidate_context", "false")
    make_persona(test_db).scoring_profile = {"certifications": [{"name": "Security+", "status": "planned"}]}
    test_db.commit()
    job = make_job(test_db, description=JD)
    llm.replies.append(_full({"A": 80}, requirement_mapping=[{"requirement": "Security+", "status": "met"}]))
    await cs.score_single_job(str(job.id), depth="full")
    assert _row(test_db, job).scoring_report[str(cvs["A"].id)]["requirement_mapping"][0]["status"] == "met"


@pytest.mark.asyncio
@pytest.mark.parametrize("source, typed", [("manual", True), ("jobspy_indeed", False), (None, False)])
async def test_the_prompt_says_what_the_user_typed(test_db, cvs, llm, source, typed):  # noqa: F811
    job = make_job(test_db, company="Exampleco", title="Engineer", location="Denver, CO", description=JD, source=source)
    llm.replies.append(_light(A=40))
    await cs.score_single_job(str(job.id), depth="light")
    lines = llm.calls[0]["prompt"].splitlines()
    for start in ("- Employer: Exampleco", "- Title: Engineer", "- Locations: Denver, CO"):
        line, = [x for x in lines if x.startswith(start)]
        assert ("typed in by the user" in line) is typed
    assert ("unless a line says otherwise" in llm.calls[0]["prompt"]) is typed
    assert "- Employment type: unknown" in lines


def test_a_hand_made_job_without_a_location_says_unknown():
    from types import SimpleNamespace
    from backend.analyzer.scoring_context import job_metadata
    rows = dict(job_metadata(SimpleNamespace(source="manual", company="X", title="", location=None, places=["Austin, TX, US"])))
    assert rows["Title"] == "unknown" and rows["Locations"] == "Austin, TX, US" and rows["Employer"].startswith("X (typed in")


def test_the_sample_resume_is_replaced_in_searches_too(test_db, cvs):
    from backend.seed import _move_off_sample
    s = _search(test_db, picks=[cvs["B"], cvs["C"]])
    _move_off_sample(test_db, cvs["B"], cvs["C"])
    test_db.commit()
    assert s.selected_resume_ids == [str(cvs["C"].id)]
