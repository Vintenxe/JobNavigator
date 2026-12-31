"""Tests that need a real PostgreSQL: the migrations and constraints SQLite cannot show.

Set JN_TEST_PG_URL to a server where databases may be created and dropped, e.g.
postgresql://postgres@127.0.0.1:5432/postgres; without it these tests skip. Each test gets a
database of its own (jn_test_<random>), dropped afterwards. Never point it at real data.
"""
import os
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest

PG_URL = os.environ.get("JN_TEST_PG_URL", "")
BASELINE_SQL = Path(__file__).parent / "fixtures" / "pg" / "baseline_3_1.sql"
needs_pg = pytest.mark.skipif(not PG_URL, reason="JN_TEST_PG_URL is not set")


@contextmanager
def pg_database(sql: str = ""):
    """Rebind the app's engine and SessionLocal to a new database, loaded with `sql`."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    import backend.models.db as m
    from backend.accounts import context as mt

    name = f"jn_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(PG_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(make_url(PG_URL).set(database=name), pool_pre_ping=True)
    old_engine, old_bind = m.engine, m.SessionLocal.kw.get("bind")
    if sql:
        raw = engine.raw_connection()
        try:
            raw.cursor().execute(sql)
            raw.commit()
        finally:
            raw.close()
        engine.dispose()    # the dump clears search_path on its connection
    m.engine = engine
    m.SessionLocal.configure(bind=engine)
    try:
        with mt.no_account_context():
            yield engine
    finally:
        m.engine = old_engine
        m.SessionLocal.configure(bind=old_bind)
        engine.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def boot():
    """What the app's startup does to the database."""
    from backend.models.db import create_tables
    from backend.seed import run_seeds
    create_tables()
    run_seeds()


@pytest.fixture
def pg_fresh():
    with pg_database() as engine:
        boot()
        yield engine


@pytest.fixture
def pg_upgraded():
    with pg_database(BASELINE_SQL.read_text(encoding="utf-8")) as engine:
        boot()
        yield engine
