from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


_settings = get_settings()
if _settings.serverless:
    # Serverless functions come and go, so let the database's own pooler (e.g. Neon's PgBouncer) pool connections.
    # prepare_threshold=None: server-side prepared statements don't survive transaction-mode pooling.
    engine = create_engine(_settings.database_url, poolclass=NullPool, connect_args={"prepare_threshold": None})
else:
    engine = create_engine(_settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
