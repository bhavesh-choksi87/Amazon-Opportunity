"""Bring the database schema up to date when the app starts (used on Vercel, where there is no shell).

A Postgres advisory lock makes sure only one starting instance runs migrations at a time; the others wait,
then find nothing left to do.
"""
from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

log = logging.getLogger(__name__)
BACKEND_DIR = Path(__file__).resolve().parents[2]
LOCK_ID = 7_314_202_612  # any fixed number unique to this app
STARTUP_LOCK_ID = 7_314_202_613  # guards demo seeding and rescoring at startup


@contextmanager
def startup_lock() -> Iterator[None]:
    """Hold a Postgres advisory lock so only one starting instance seeds or rescores at a time.

    Several serverless instances often start together (e.g. right after a deploy). Without the lock they all
    see an empty products table and try to insert the same demo rows, and all but one crash on startup.
    Uses the direct (unpooled) connection, because session advisory locks do not survive a transaction pooler.
    """
    url = get_settings().migration_database_url
    if not url.startswith("postgresql"):
        yield
        return
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT pg_advisory_lock(:id)"), {"id": STARTUP_LOCK_ID})
            try:
                yield
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": STARTUP_LOCK_ID})
    finally:
        engine.dispose()


def upgrade_to_head() -> None:
    from alembic import command
    from alembic.config import Config

    settings = get_settings()
    url = settings.migration_database_url
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    engine = create_engine(url, poolclass=NullPool)
    with engine.connect() as conn:
        conn.execute(text("SELECT pg_advisory_lock(:id)"), {"id": LOCK_ID})
        try:
            command.upgrade(cfg, "head")
            log.info("Database schema is up to date")
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": LOCK_ID})
    engine.dispose()
