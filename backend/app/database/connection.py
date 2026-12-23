"""Database connection: MySQL 8 via the document store in ``docstore.py``."""

from __future__ import annotations

from app.config.settings import settings
from app.database.docstore import DocStore

database: DocStore | None = None


def connect_to_database() -> DocStore:
    global database
    if database is not None:
        return database
    if not settings.DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set (expected mysql+pymysql://user:pass@host:3306/db)")
    store = DocStore(settings.DATABASE_URL)
    try:
        store.ping()
        store.ensure_all()
    except Exception as error:
        store.close()
        raise RuntimeError(f"MySQL connection failed: {error}") from error
    database = store
    print("MySQL connected")
    return database


def close_database_connection() -> None:
    global database
    if database is not None:
        database.close()
    database = None
    print("MySQL connection closed")


def get_database() -> DocStore:
    if database is None:
        # Background threads and scripts may call this before the app lifespan ran.
        return connect_to_database()
    return database
