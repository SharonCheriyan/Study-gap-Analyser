from collections.abc import Generator
import logging
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

logger = logging.getLogger(__name__)


def get_safe_db_diagnostics(database_url: str) -> dict[str, Any]:
    """Return non-secret connection metadata parsed from a SQLAlchemy database URL."""
    parsed = make_url(database_url)
    return {
        "driver": parsed.drivername,
        "host": parsed.host,
        "port": parsed.port,
        "username": parsed.username,
        "database": parsed.database,
        "sslmode": parsed.query.get("sslmode"),
    }


def log_safe_db_diagnostics(
    database_url: str,
    source: str = "app",
    target_logger: logging.Logger | None = None,
) -> dict[str, Any]:
    """Log safe database connection metadata without exposing passwords or full URLs."""
    active_logger = target_logger or logger
    info = get_safe_db_diagnostics(database_url)
    active_logger.info(
        "[%s] Database target: driver=%s host=%s port=%s username=%s database=%s sslmode=%s",
        source,
        info["driver"],
        info["host"],
        info["port"],
        info["username"],
        info["database"],
        info["sslmode"],
    )
    host = (info["host"] or "").lower()
    if host.endswith(".pooler.supabase.com") and info["username"] == "postgres":
        active_logger.warning(
            "[%s] Supabase pooler host detected with username 'postgres' (missing '.<project-ref>' suffix).",
            source,
        )
    return info


def _build_engine():
    settings = get_settings()
    log_safe_db_diagnostics(settings.database_url, source="sqlalchemy")
    connect_args: dict[str, Any] = {}
    is_sqlite = settings.database_url.startswith("sqlite")
    if is_sqlite:
        connect_args["check_same_thread"] = False
    else:
        connect_args["connect_timeout"] = 10
    engine_instance = create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args=connect_args,
    )
    if is_sqlite:
        @event.listens_for(engine_instance, "connect")
        def _enable_sqlite_fks(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return engine_instance


engine = _build_engine()
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session per request and ensure cleanup."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
