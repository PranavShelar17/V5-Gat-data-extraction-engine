"""Pytest fixtures providing isolated test database execution without modifying production data."""

from __future__ import annotations

from pathlib import Path
import sys

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.database.session import build_engine, get_session_factory

TEST_DB_NAME = "acis_v6_test"


@pytest.fixture(scope="session")
def test_engine():
    """Create isolated acis_v6_test database with PostGIS + Alembic schema for tests."""
    settings = get_settings()
    admin_engine = build_engine(settings.build_database_url("postgres"))
    with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": TEST_DB_NAME}
        ).scalar_one_or_none()
        if exists:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :d AND pid <> pg_backend_pid()"
                ),
                {"d": TEST_DB_NAME},
            )
            conn.execute(text(f'DROP DATABASE "{TEST_DB_NAME}"'))
        conn.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    admin_engine.dispose()

    test_url = settings.build_database_url(TEST_DB_NAME)
    eng = build_engine(test_url)
    with eng.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis_topology"))
        conn.execute(text('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"'))

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("path_separator", "os")
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", test_url)
    command.upgrade(alembic_cfg, "head")

    yield eng

    eng.dispose()
    cleanup_engine = build_engine(settings.build_database_url("postgres"))
    with cleanup_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"
            ),
            {"d": TEST_DB_NAME},
        )
        conn.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}"'))
    cleanup_engine.dispose()


@pytest.fixture()
def db_session(test_engine):
    """Per-test transactional rollback session keeping tests fast and clean."""
    connection = test_engine.connect()
    trans = connection.begin()
    Session = get_session_factory()
    session = Session(bind=connection)
    try:
        yield session
    finally:
        session.close()
        if trans.is_active:
            trans.rollback()
        connection.close()
