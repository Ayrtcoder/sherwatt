"""Pruebas del motor de base de datos (D§3)."""

from pathlib import Path

from sqlalchemy import text

from app.db import build_engine


def test_sqlite_uses_wal(tmp_path: Path) -> None:
    engine = build_engine(f"sqlite:///{tmp_path / 'prueba.db'}")
    with engine.connect() as connection:
        mode = connection.execute(text("PRAGMA journal_mode")).scalar()
    engine.dispose()
    assert str(mode).lower() == "wal"


def test_session_can_query(tmp_path: Path) -> None:
    engine = build_engine(f"sqlite:///{tmp_path / 'prueba.db'}")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT 1")).scalar() == 1
    engine.dispose()
