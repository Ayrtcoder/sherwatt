"""Crea las tablas de Sherwatt en la base de DATABASE_URL.

Uso (desde backend/):  python -m scripts.crear_tablas
Se puede ejecutar varias veces: solo crea lo que falta y no borra datos.
"""

import logging

from sqlalchemy import inspect

from app.config import get_settings
from app.db import build_engine, create_tables

logger = logging.getLogger(__name__)


def main(database_url: str | None = None) -> list[str]:
    """Crea las tablas y devuelve sus nombres."""
    url = database_url or get_settings().database_url
    engine = build_engine(url)
    try:
        create_tables(engine)
        tables = sorted(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    where = engine.url.database or engine.url.render_as_string(hide_password=True)
    logger.info("Tablas listas en %s: %s", where, ", ".join(tables))
    return tables


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
