"""B8: plano.json, areas.json, carga en equipos y GET /plano (D§2, D§2.1)."""

import json
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import Settings
from app.db import build_engine, create_tables
from app.models import Equipment, Meter
from app.services.areas import load_areas
from app.services.demo_loader import load_site
from app.services.plan.processed import load_plan, plan_areas, save_plan
from tests.plan.reference import (
    EXAMPLES_DIR,
    PROCESSED_DIR,
    reference_plan,
    salaverry_generals,
)
from tests.test_api_sedes import API, make_client

SITE = "salaverry"


def test_plan_round_trip(tmp_path: Path) -> None:
    plan = reference_plan()
    save_plan(plan, tmp_path)
    assert load_plan(tmp_path) == plan


def test_missing_plan_is_none(tmp_path: Path) -> None:
    assert load_plan(tmp_path) is None


def test_areas_from_reference_match_the_current_file() -> None:
    """areas.json que sale del plano = el escrito a mano desde la referencia."""
    areas = {a.medidor: a for a in plan_areas(reference_plan(), salaverry_generals())}
    assert areas == load_areas(PROCESSED_DIR)


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[TestClient, Session]]:
    """Salaverry con un plano.json armado desde la referencia, cargada en una base nueva."""
    root = tmp_path_factory.mktemp("plano")
    data_dir = root / "data"
    shutil.copytree(PROCESSED_DIR, data_dir / "procesado" / SITE)
    save_plan(reference_plan(), data_dir / "procesado" / SITE)
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(root / 'plano.db').as_posix()}",
        data_dir=data_dir,
    )
    engine = build_engine(settings.database_url)
    create_tables(engine)
    with Session(engine) as session:
        load_site(session, data_dir, SITE, settings.tipo_cambio)
    with Session(engine) as session:
        yield make_client(engine, settings), session
    engine.dispose()


def test_cells_are_not_loaded(loaded: tuple[TestClient, Session]) -> None:
    _, session = loaded
    rows = session.exec(select(Equipment)).all()
    assert len(rows) == len(reference_plan().elementos) - 3  # 3 celdas
    assert not any(r.codigo.startswith("Celda") for r in rows if r.codigo)


def test_equipment_is_linked_to_meters(loaded: tuple[TestClient, Session]) -> None:
    _, session = loaded
    meters = {m.id: m.nombre for m in session.exec(select(Meter)).all()}
    rows = {r.codigo: r for r in session.exec(select(Equipment)).all()}
    assert meters[rows["TF-UMAS1"].medidor_id] == "TF-UMAS 1"
    assert rows["TG-TR2"].fuente == "IE-02"
    assert rows["TR-1"].padre_id is None  # su padre es una celda


def test_plan_endpoint_matches_the_api_example(loaded: tuple[TestClient, Session]) -> None:
    """Cada elemento de ejemplos_api/plano.json sale igual en /plano."""
    client, _ = loaded
    response = client.get(f"{API}/sedes/1/plano")
    assert response.status_code == 200
    got = {e["id"]: e for e in response.json()["elementos"]}
    expected = json.loads((EXAMPLES_DIR / "plano.json").read_text(encoding="utf-8"))
    for item in expected["elementos"]:
        assert got[item["id"]] == item, item["id"]
    assert got["TG-E"]["tipo"] == "equipo"  # grupo electrógeno
