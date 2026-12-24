"""SQLAlchemy database session and base model.

Supports two database backends selected via ``settings.effective_database_url``:

* SQLite (default, local development and tests) — a single file-backed
  database using :class:`sqlalchemy.pool.StaticPool`.
* PostgreSQL (production) — ``postgresql+psycopg2://`` URLs using
  :class:`sqlalchemy.pool.QueuePool` with bounded connection pooling.

The PostgreSQL driver (``psycopg2`` / ``psycopg[binary]``) and
``langgraph-checkpoint-postgres`` are not hard dependencies.  Engine objects
are constructed without connecting, so the application imports and starts on
SQLite even when the PostgreSQL driver is not installed.  A PostgreSQL URL
only fails at connection time if the driver and a running instance are
missing.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import QueuePool, StaticPool

from career_compass.config import settings

# ---------------------------------------------------------------------------
# Declarative base
# ---------------------------------------------------------------------------


class Base(DeclarativeBase):
    pass


# ---------------------------------------------------------------------------
# Engine factory
# ---------------------------------------------------------------------------


def _connect_args(url: str) -> dict:
    if url.startswith("sqlite"):
        # check_same_thread=False allows the checkpointer and request threads
        # to share the single SQLite connection in dev/tests.
        return {"check_same_thread": False}
    return {}


def create_app_engine(url: str) -> Engine:
    """Create a SQLAlchemy engine appropriate to ``url``'s dialect."""
    if url.startswith("sqlite"):
        return create_engine(
            url,
            connect_args=_connect_args(url),
            poolclass=StaticPool,
            echo=settings.database_echo,
        )
    # PostgreSQL (and any other URL-based dialect): bounded connection pool.
    return create_engine(
        url,
        connect_args=_connect_args(url),
        poolclass=QueuePool,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout,
        echo=settings.database_echo,
    )


engine: Engine = create_app_engine(settings.effective_database_url)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


# ---------------------------------------------------------------------------
# Session dependency
# ---------------------------------------------------------------------------


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def engine_for_path(db_path):
    """Create a standalone engine/session for a given path (useful for tests)."""
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=eng)
    return sessionmaker(autocommit=False, autoflush=False, bind=eng)


def dispose_engine() -> None:
    """Dispose of the connection pool (called on application shutdown)."""
    engine.dispose()


# ---------------------------------------------------------------------------
# LangGraph checkpointer factory
# ---------------------------------------------------------------------------


def _normalize_checkpointer_url(url: str) -> str:
    """Normalize a SQLAlchemy database URL for LangGraph checkpointers.

    SQLite file paths are passed through.  PostgreSQL URLs have the SQLAlchemy
    driver suffix removed so libpq/psycopg can parse them.
    """
    if url.startswith("sqlite"):
        return url.replace("sqlite:///", "", 1)
    if "+" in url.split("://", 1)[0]:
        scheme, _, rest = url.partition("://")
        base_scheme = scheme.split("+", 1)[0]
        return f"{base_scheme}://{rest}"
    return url


def build_checkpointer(
    database_url: str | None = None,
    checkpoint_path: str | Path | None = None,
):
    """Return a LangGraph async checkpointer for the configured database.

    SQLite (default) uses :class:`langgraph.checkpoint.sqlite.aio.AsyncSqliteSaver`
    backed by ``settings.checkpoint_db_path`` (a separate file from the app
    database).  PostgreSQL uses
    :class:`langgraph.checkpoint.postgres.aio.AsyncPostgresSaver` when
    ``langgraph-checkpoint-postgres`` is installed; otherwise the factory falls
    back to SQLite checkpointing and logs a warning.  Conversation and workflow
    state only survive restarts when the matching durable checkpointer is
    available.
    """
    import logging

    logger = logging.getLogger(__name__)
    url = database_url or settings.effective_database_url

    if url.startswith("sqlite"):
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        path = Path(checkpoint_path) if checkpoint_path else settings.checkpoint_db_path
        return AsyncSqliteSaver.from_conn_string(str(path.expanduser().resolve()))

    # PostgreSQL path.
    try:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        return AsyncPostgresSaver.from_conn_string(
            _normalize_checkpointer_url(url)
        )
    except ImportError:
        logger.warning(
            "langgraph-checkpoint-postgres is not installed; falling back to "
            "SQLite checkpointing. Conversation/workflow state will NOT survive "
            "restarts on a PostgreSQL database until it is installed."
        )
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        path = Path(checkpoint_path) if checkpoint_path else settings.checkpoint_db_path
        return AsyncSqliteSaver.from_conn_string(str(path.expanduser().resolve()))
