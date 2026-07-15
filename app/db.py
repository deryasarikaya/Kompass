"""Database engine and session handling (SQLAlchemy 2.x).

PostgreSQL in production; the models only use portable column types (JSON instead
of JSONB/ARRAY) so the whole test suite runs against in-memory SQLite too.
"""
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import config


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    # Render/Heroku style URLs sometimes use the deprecated postgres:// scheme
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    kwargs = {"pool_pre_ping": True} if url.startswith("postgresql") else {}
    return create_engine(url, **kwargs)


engine = _make_engine(config.DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db() -> None:
    """Create all tables. Idempotent — safe to call on every startup (MVP-level
    migrations; for schema changes beyond the MVP, switch to Alembic)."""
    from app import models  # noqa: F401  (register models with Base)

    Base.metadata.create_all(engine)


@contextmanager
def session_scope():
    """Transactional scope: commit on success, rollback on error."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
