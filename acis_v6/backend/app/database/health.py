"""Database connectivity and PostGIS extension verification helpers."""

from __future__ import annotations

from dataclasses import dataclass
from sqlalchemy import Engine, text

from app.database.session import get_engine


@dataclass(frozen=True)
class DatabaseHealthStatus:
    """Verified PostgreSQL and PostGIS readiness snapshot."""

    connected: bool
    database_name: str
    postgres_version: str
    postgis_version: str | None
    postgis_topology_installed: bool
    is_target_acis_v6: bool


def check_database_health(engine: Engine | None = None) -> DatabaseHealthStatus:
    """Run non-destructive queries verifying PostgreSQL, PostGIS, and target DB name."""
    db_engine = engine or get_engine()
    with db_engine.connect() as conn:
        db_name = conn.execute(text("SELECT current_database()")).scalar_one()
        pg_version = conn.execute(text("SELECT version()")).scalar_one()
        postgis_ver = conn.execute(
            text(
                "SELECT extversion FROM pg_extension WHERE extname = 'postgis'"
            )
        ).scalar_one_or_none()
        topo_ver = conn.execute(
            text(
                "SELECT extversion FROM pg_extension WHERE extname = 'postgis_topology'"
            )
        ).scalar_one_or_none()
    return DatabaseHealthStatus(
        connected=True,
        database_name=str(db_name),
        postgres_version=str(pg_version),
        postgis_version=str(postgis_ver) if postgis_ver else None,
        postgis_topology_installed=topo_ver is not None,
        is_target_acis_v6=str(db_name).startswith("acis_v6"),
    )
