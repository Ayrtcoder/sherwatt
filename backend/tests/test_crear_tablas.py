"""Pruebas del script crear_tablas (B2)."""

from pathlib import Path

from sqlalchemy import text

from app.db import build_engine
from scripts.crear_tablas import main


def test_creates_all_tables(tmp_path: Path) -> None:
    tables = main(f"sqlite:///{tmp_path / 'demo.db'}")
    assert "sedes" in tables
    assert "consumo_15min" in tables
    assert "energia_mensual" in tables
    assert len(tables) == 9


def test_can_run_twice_without_losing_data(tmp_path: Path) -> None:
    url = f"sqlite:///{tmp_path / 'demo.db'}"
    main(url)
    engine = build_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO sedes (nombre, estado, etapa, moneda_base, creado_en) "
                "VALUES ('Sede', 'lista', 'listo', 'PEN', '2026-01-01 00:00:00')"
            )
        )
    main(url)
    with engine.connect() as connection:
        count = connection.execute(text("SELECT COUNT(*) FROM sedes")).scalar()
    engine.dispose()
    assert count == 1
