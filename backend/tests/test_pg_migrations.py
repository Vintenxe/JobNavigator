"""Upgrade from the exact baseline release, and a clean install, on a real PostgreSQL."""
import logging

import pytest
from sqlalchemy import inspect, text

import backend.seed as seed
from backend import upgrade_backup as ub
from backend.models import db as m
from backend.tests.pg_support import BASELINE_SQL, boot, needs_pg, pg_database, pg_fresh, pg_upgraded  # noqa: F401

pytestmark = needs_pg

TABLES = ("accounts", "searches", "resumes", "jobs", "applications", "scrape_log", "personas", "settings", "companies")


def _rows(engine, table, cols="*"):
    with engine.connect() as c:
        return [dict(r) for r in c.execute(text(f"select {cols} from {table} order by 1")).mappings()]


def test_the_upgrade_keeps_every_row_and_value():
    with pg_database(BASELINE_SQL.read_text(encoding="utf-8")) as engine:
        before = {t: _rows(engine, t) for t in TABLES}
        boot()
        for table in TABLES:
            after = {str(r["id"]): r for r in _rows(engine, table)}
            for row in before[table]:
                now = after.get(str(row["id"]))
                assert now is not None, f"{table} lost {row['id']}"
                changed = {k: (v, now.get(k)) for k, v in row.items() if now.get(k) != v}
                assert not changed, f"{table}: {changed}"
        assert not seed.migration_failures


def test_new_columns_arrive_empty_so_old_rows_keep_their_meaning(pg_upgraded):
    for s in _rows(pg_upgraded, "searches"):
        assert s["search_terms"] is None and s["job_types"] is None and s["group_budget"] is None
        assert s["selected_resume_ids"] is None
    assert all(r["kept"] is None for r in _rows(pg_upgraded, "job_sightings"))
    assert all(r["run_id"] is None for r in _rows(pg_upgraded, "llm_call_log"))
    legacy = [s for s in _rows(pg_upgraded, "searches") if s["name"].startswith("Legacy, comma")]
    assert len(legacy) == 2
    assert {s["search_term"] for s in legacy} == {'"network engineer", OR (sysadmin AND linux)'}
    assert all(s["title_exclude_keywords"] == ["intern", "junior", "associate"] for s in legacy)
    job = _rows(pg_upgraded, "jobs")[0]
    assert job["score_meta"] is None and job["ignored_reason"] is None and job["pay_min"] is None
    assert job["posting_hash"] is None      # nothing was scored under this release yet


def test_a_second_and_third_boot_change_nothing(pg_upgraded):
    before = {t: _rows(pg_upgraded, t) for t in TABLES + ("job_sightings",)}
    boot()
    boot()
    assert {t: _rows(pg_upgraded, t) for t in before} == before


def test_each_stored_job_gets_one_sighting_of_its_own_account(pg_upgraded):
    jobs = {j["id"]: j for j in _rows(pg_upgraded, "jobs")}
    sightings = _rows(pg_upgraded, "job_sightings")
    assert len(sightings) == len(jobs) == 2
    for s in sightings:
        job = jobs[s["job_id"]]
        assert (s["account_id"], s["search_id"], s["source"]) == (job["account_id"], job["search_id"], job["source"])
        assert s["first_seen_at"] == job["discovered_at"]


def test_the_previous_release_can_still_write(pg_upgraded):
    """Rollback of the code alone: an insert that names none of the new columns works."""
    with pg_upgraded.begin() as c:
        account = c.execute(text("select id from accounts limit 1")).scalar()
        c.execute(text("insert into searches (id, name, account_id) values (gen_random_uuid(), 'old code', :a)"),
                  {"a": account})
        c.execute(text("insert into jobs (id, external_id, account_id) values (gen_random_uuid(), 'old-code', :a)"),
                  {"a": account})
        c.execute(text("insert into scrape_log (id, account_id) values (gen_random_uuid(), :a)"), {"a": account})


def test_a_clean_install_matches_the_models(pg_fresh):
    assert not seed.migration_failures
    tables = set(inspect(pg_fresh).get_table_names())
    assert {t.name for t in m.Base.metadata.sorted_tables} <= tables


def test_a_missing_column_stops_startup(monkeypatch, caplog):
    monkeypatch.setattr(seed, "REQUIRED_COLUMN_STATEMENTS",
                        [s for s in seed.REQUIRED_COLUMN_STATEMENTS if "search_terms" not in s])
    with pg_database(BASELINE_SQL.read_text(encoding="utf-8")):
        with pytest.raises(seed.MigrationFailed, match="searches.search_terms"):
            boot()


def test_a_failed_optional_statement_is_reported_not_hidden(monkeypatch):
    monkeypatch.setattr(seed, "ACCOUNT_INDEX_STATEMENTS", ["CREATE INDEX nope ON jobs (no_such_column)"])
    with pg_database():
        boot()
        assert len(seed.migration_failures) == 1
        from backend.main import health_check
        assert health_check()["schema"]["status"] == "degraded"
    seed.migration_failures.clear()


def test_the_same_release_with_a_new_schema_is_backed_up_first(caplog):
    with pg_database(BASELINE_SQL.read_text(encoding="utf-8")) as engine:
        state = ub.read_state(engine)
        assert (state.marker, state.schema) == ("3.1", "1")
        dumps = []

        def dump(prefix):
            dumps.append(prefix)
            return {"file": prefix + "x.sql", "size_mb": 1}
        assert ub.prepare_upgrade(state, dump=dump).backup is True
        assert dumps == ["pre_upgrade_3.1-s1_to_3.1-s2_"]
        boot()
        ub.mark_booted(engine)
        assert ub.prepare_upgrade(ub.read_state(engine), dump=lambda p: pytest.fail("dumped again")).backup is False


def test_an_empty_server_takes_no_backup():
    with pg_database() as engine:
        assert ub.prepare_upgrade(ub.read_state(engine), dump=lambda p: pytest.fail("dumped")).backup is False


def test_deleting_a_job_or_a_search_keeps_the_other(pg_upgraded, caplog):
    with pg_upgraded.begin() as c:
        c.execute(text("update jobs set search_id = null"))
        c.execute(text("update scrape_log set search_id = null"))
        c.execute(text("delete from searches"))
        assert c.execute(text("select count(*) from job_sightings where search_id is null")).scalar() == 2
        c.execute(text("delete from applications"))
        c.execute(text("delete from jobs"))
        assert c.execute(text("select count(*) from job_sightings")).scalar() == 0
