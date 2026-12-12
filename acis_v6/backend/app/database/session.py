"""SQLAlchemy Engine and Session factory for ACIS V6 PostgreSQL/PostGIS."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def build_engine(database_url: str | None = None, echo: bool = False) -> Engine:
    """Create a configured SQLAlchemy engine with pre-ping connection validation."""
    settings = get_settings()
    url = database_url or settings.build_database_url()
    return create_engine(
        url,
        echo=echo,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        future=True,
    )


_default_engine: Engine | None = None
_default_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """Return cached default SQLAlchemy engine."""
    global _default_engine
    if _default_engine is None:
        _default_engine = build_engine()
    return _default_engine


def get_session_factory(engine: Engine | None = None) -> sessionmaker[Session]:
    """Return sessionmaker bound to default or provided engine."""
    global _default_session_factory
    if engine is not None:
        return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)
    if _default_session_factory is None:
        _default_session_factory = sessionmaker(
            bind=get_engine(),
            autoflush=False,
            expire_on_commit=False,
            class_=Session,
        )
    return _default_session_factory


@contextmanager
def session_scope(engine: Engine | None = None) -> Iterator[Session]:
    """Transactional context manager that commits on success and rolls back on failure."""
    factory = get_session_factory(engine=engine)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
