"""Base temporal con la sede de demo (data/procesado/), para las pruebas del chat."""

from pathlib import Path

from sqlalchemy.engine import Engine
from sqlmodel import Session

from app.config import BACKEND_DIR, Settings
from app.db import build_engine, create_tables
from app.services.demo_loader import load_site

DATA_DIR = BACKEND_DIR.parent / "data"


def demo_engine(folder: Path) -> tuple[Engine, Settings]:
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(folder / 'chat.db').as_posix()}",
        data_dir=DATA_DIR,
    )
    engine = build_engine(settings.database_url)
    create_tables(engine)
    with Session(engine) as session:
        [carpeta] = [p.parent.name for p in (DATA_DIR / "procesado").glob("*/sede.json")]
        load_site(session, settings.data_dir, carpeta, settings.tipo_cambio)
    return engine, settings
