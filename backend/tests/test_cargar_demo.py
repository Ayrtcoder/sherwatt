"""B12: cargar_demo crea la base con las sedes de data/procesado/ sin llamar a la IA."""

import logging
import shutil
from pathlib import Path

import pytest
from sqlalchemy import func
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from app.config import BACKEND_DIR, Settings
from app.db import build_engine
from app.models import (
    Action,
    Bill,
    BillCharge,
    Consumption15Min,
    Finding,
    Meter,
    MonthlyEnergy,
    Site,
    SiteStage,
    SiteStatus,
)
from app.services.detectors import REGISTRY
from scripts import cargar_demo

REAL_DATA_DIR = BACKEND_DIR.parent / "data"
SALAVERRY = "salaverry"


def make_settings(tmp_path: Path, data_dir: Path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'demo.db').as_posix()}",
        data_dir=data_dir,
    )


def count(session: Session, table: type) -> int:
    return session.exec(select(func.count()).select_from(table)).one()


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory) -> tuple[Settings, Engine]:
    """Base cargada una vez con los datos reales del repositorio."""
    settings = make_settings(tmp_path_factory.mktemp("demo"), REAL_DATA_DIR)
    engine = build_engine(settings.database_url)
    assert cargar_demo.main([], settings=settings) == 0
    yield settings, engine
    engine.dispose()


def test_loads_salaverry(loaded: tuple[Settings, Engine]) -> None:
    _, engine = loaded
    with Session(engine) as session:
        [site] = session.exec(select(Site)).all()
        assert site.carpeta == SALAVERRY
        assert site.estado == SiteStatus.READY
        assert site.etapa == SiteStage.DONE
        assert count(session, Meter) > 0
        assert count(session, Consumption15Min) > 0
        assert count(session, MonthlyEnergy) > 0
        bills = session.exec(select(Bill).order_by(Bill.mes)).all()
        assert [b.mes for b in bills] == [f"2026-{m:02d}" for m in range(4, 10)]
        assert all(b.valido for b in bills)
        assert count(session, BillCharge) > 0


def test_meter_references_use_ids(loaded: tuple[Settings, Engine]) -> None:
    _, engine = loaded
    with Session(engine) as session:
        meters = {m.id: m for m in session.exec(select(Meter)).all()}
        children = [m for m in meters.values() if m.padre_id is not None]
        duplicates = [m for m in meters.values() if m.duplicado_de is not None]
        assert children and duplicates
        assert all(meters[m.padre_id].es_general for m in children)


def test_findings_in_registry_order(loaded: tuple[Settings, Engine]) -> None:
    """Ids 1 a 13 en el orden del registro (specs/ejemplos_api/README.md)."""
    _, engine = loaded
    with Session(engine) as session:
        findings = session.exec(select(Finding).order_by(Finding.id)).all()
        assert [f.id for f in findings] == list(range(1, 14))
        assert [f.detector for f in findings] == [d.id for d in REGISTRY]
        if (REAL_DATA_DIR / "procesado" / SALAVERRY / "textos.json").exists():
            assert all(f.titulo and f.explicacion for f in findings)
        else:
            assert all(f.titulo is None and f.explicacion is None for f in findings)
        actions = session.exec(select(Action).order_by(Action.id)).all()
        assert [a.hallazgo_id for a in actions] == [2, 5, 6, 7, 8, 9, 10, 11, 12]


def test_stops_if_database_has_sites(
    loaded: tuple[Settings, Engine], caplog: pytest.LogCaptureFixture
) -> None:
    settings, engine = loaded
    with caplog.at_level(logging.ERROR):
        assert cargar_demo.main([], settings=settings) == 1
    assert cargar_demo.ALREADY_LOADED in caplog.text
    with Session(engine) as session:
        assert count(session, Site) == 1
        assert count(session, Finding) == 13


def test_reset_reloads_once(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, REAL_DATA_DIR)
    engine = build_engine(settings.database_url)
    try:
        assert cargar_demo.main([], settings=settings) == 0
        assert cargar_demo.main(["--reiniciar"], settings=settings) == 0
        with Session(engine) as session:
            assert count(session, Site) == 1
            assert count(session, Finding) == 13
            assert session.exec(select(Finding.id).order_by(Finding.id)).first() == 1
    finally:
        engine.dispose()


def test_only_folders_with_site_file(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    (data_dir / "procesado" / "sin_sede_json").mkdir(parents=True)
    assert cargar_demo.demo_folders(data_dir) == []
    settings = make_settings(tmp_path, data_dir)
    assert cargar_demo.main([], settings=settings) == 1


def test_folder_name_comes_from_disk(tmp_path: Path) -> None:
    """La carpeta se toma del disco (la genera el backend), con cualquier nombre."""
    data_dir = tmp_path / "data"
    shutil.copytree(REAL_DATA_DIR / "procesado" / SALAVERRY, data_dir / "procesado" / "otra")
    settings = make_settings(tmp_path, data_dir)
    engine = build_engine(settings.database_url)
    try:
        assert cargar_demo.main([], settings=settings) == 0
        with Session(engine) as session:
            [site] = session.exec(select(Site)).all()
            assert site.carpeta == "otra"
    finally:
        engine.dispose()
