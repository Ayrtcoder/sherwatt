"""Motor de base de datos (SQLModel). Solo depende de DATABASE_URL."""

from collections.abc import Iterator
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, create_engine

from app.config import get_settings


def _enable_sqlite_wal(dbapi_connection: Any, _connection_record: Any) -> None:
    """Activa el modo WAL para que lecturas y escrituras no se bloqueen."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
    finally:
        cursor.close()


def build_engine(database_url: str) -> Engine:
    """Crea el motor. Lo propio de SQLite se aplica solo si el motor es SQLite."""
    is_sqlite = database_url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(database_url, connect_args=connect_args)
    if is_sqlite:
        event.listen(engine, "connect", _enable_sqlite_wal)
    return engine


engine = build_engine(get_settings().database_url)


def get_session() -> Iterator[Session]:
    """Sesión de base de datos para usar como dependencia de FastAPI."""
    with Session(engine) as session:
        yield session
