"""Crea la base de la demo con las sedes ya procesadas, sin llamar a la IA (B12).

Uso (desde backend/):
    python -m scripts.cargar_demo               # base nueva o vacía
    python -m scripts.cargar_demo --reiniciar   # borra la base y vuelve a cargar

Carga cada carpeta de DATA_DIR/procesado/ que tenga sede.json y corre los
detectores. Si la base ya tiene sedes, no toca nada salvo con --reiniciar.
"""

import argparse
import logging
import sys

from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel

from app.config import Settings, get_settings
from app.db import build_engine, create_tables
from app.services.agents.clarity_reviewer import TextError
from app.services.demo_loader import demo_folders, has_sites, load_site

logger = logging.getLogger(__name__)

ALREADY_LOADED = "La base ya tiene sedes. Usa --reiniciar para borrarla y volver a cargar la demo."
NOTHING_TO_LOAD = "No hay sedes para cargar: ninguna carpeta de datos procesados tiene sede.json."


class DemoLoadError(Exception):
    """La demo no se pudo cargar; el mensaje es para la persona que corre el script."""


def load_demo(engine: Engine, settings: Settings, reset: bool = False) -> list[int]:
    """Carga todas las sedes de demo y devuelve sus ids."""
    folders = demo_folders(settings.data_dir)
    if not folders:
        raise DemoLoadError(NOTHING_TO_LOAD)
    if reset:
        import app.models  # noqa: F401  (registra las tablas)

        SQLModel.metadata.drop_all(engine)
    create_tables(engine)
    with Session(engine) as session:
        if has_sites(session):
            raise DemoLoadError(ALREADY_LOADED)
        ids: list[int] = []
        for folder in folders:
            site = load_site(session, settings.data_dir, folder, settings.tipo_cambio)
            if site.id is not None:
                ids.append(site.id)
    return ids


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description="Carga la demo en la base de datos.")
    parser.add_argument(
        "--reiniciar", action="store_true", help="borra todas las tablas antes de cargar"
    )
    args = parser.parse_args(argv)
    settings = settings or get_settings()
    engine = build_engine(settings.database_url)
    try:
        ids = load_demo(engine, settings, reset=args.reiniciar)
    except (DemoLoadError, TextError) as error:
        logger.error("%s", error)
        return 1
    finally:
        engine.dispose()
    logger.info("Demo lista: %d sede(s) cargada(s).", len(ids))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
