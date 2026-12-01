"""B13: los endpoints de lectura responden como specs/ejemplos_api/ con los datos reales.

Los campos que escribe la IA (README de ejemplos_api, "Texto de ejemplo") no se
comparan: hasta el asesor (B14) vienen null o con el texto base del detector.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlmodel import Session

from app.config import BACKEND_DIR, Settings
from app.db import build_engine, create_tables, get_session
from app.main import create_app
from app.models import (
    Action,
    Finding,
    FindingCertainty,
    Screen,
    Site,
    SiteStage,
    SiteStatus,
    Urgency,
)
from app.schemas.plano import Plano
from app.services.demo_loader import load_site

DATA_DIR = BACKEND_DIR.parent / "data"
EXAMPLES_DIR = BACKEND_DIR.parent / "specs" / "ejemplos_api"
API = "/api/v1"

# Campos que redacta la IA (texto de ejemplo en ejemplos_api).
AI_FINDING_FIELDS = {"titulo", "explicacion"}
AI_ACTION_FIELDS = {"que_hacer", "costo"}


def example(name: str) -> Any:
    return json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8"))


def without(item: dict[str, Any], fields: set[str]) -> dict[str, Any]:
    return {k: v for k, v in item.items() if k not in fields}


def make_client(engine: Engine, settings: Settings) -> TestClient:
    app = create_app(settings)

    def session_override() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = session_override
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(scope="module")
def api(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    """API con la base cargada desde data/procesado/ (lo mismo que cargar_demo)."""
    folder = tmp_path_factory.mktemp("api")
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(folder / 'api.db').as_posix()}",
        data_dir=DATA_DIR,
    )
    engine = build_engine(settings.database_url)
    create_tables(engine)
    with Session(engine) as session:
        [carpeta] = [p.parent.name for p in (DATA_DIR / "procesado").glob("*/sede.json")]
        load_site(session, settings.data_dir, carpeta, settings.tipo_cambio)
    yield make_client(engine, settings)
    engine.dispose()


# --- Datos reales contra los ejemplos ------------------------------------------------


def test_sedes(api: TestClient) -> None:
    response = api.get(f"{API}/sedes")
    assert response.status_code == 200
    assert response.json() == example("sedes.json")


def test_sede(api: TestClient) -> None:
    assert api.get(f"{API}/sedes/1").json() == example("sede.json")


def test_plata(api: TestClient) -> None:
    got = api.get(f"{API}/sedes/1/plata").json()
    expected = example("plata.json")
    assert without(got, {"hallazgos"}) == without(expected, {"hallazgos"})
    assert [without(h, AI_FINDING_FIELDS) for h in got["hallazgos"]] == [
        without(h, AI_FINDING_FIELDS) for h in expected["hallazgos"]
    ]


def test_fallas_same_order_and_numbers(api: TestClient) -> None:
    got = api.get(f"{API}/sedes/1/fallas").json()
    assert [without(h, AI_FINDING_FIELDS) for h in got] == [
        without(h, AI_FINDING_FIELDS) for h in example("fallas.json")
    ]
    # Sin asesor (B14) los textos vienen null, como permite el contrato.
    assert all(h["titulo"] is None and h["explicacion"] is None for h in got)


def test_acciones_same_order_and_numbers(api: TestClient) -> None:
    got = api.get(f"{API}/sedes/1/acciones").json()
    assert [without(a, AI_ACTION_FIELDS) for a in got] == [
        without(a, AI_ACTION_FIELDS) for a in example("acciones.json")
    ]


@pytest.mark.parametrize(
    ("finding_id", "name"),
    [(6, "evidencia_serie.json"), (8, "evidencia_barras.json"), (11, "evidencia_plano.json")],
)
def test_evidencia(api: TestClient, finding_id: int, name: str) -> None:
    response = api.get(f"{API}/sedes/1/evidencia/{finding_id}")
    assert response.status_code == 200
    assert response.json() == example(name)


def test_evidence_uses_area_names(api: TestClient) -> None:
    """La barra de un área se llama con su nombre para mostrar (D§8)."""
    names = [s["nombre"] for s in api.get(f"{API}/sedes/1/evidencia/1").json()["series"]]
    assert names == [a["area"] for a in example("plata.json")["por_area"]]


def test_every_evidence_matches_contract(api: TestClient) -> None:
    for finding_id in range(1, 14):
        assert api.get(f"{API}/sedes/1/evidencia/{finding_id}").status_code == 200


def test_technical_finding_is_not_listed(api: TestClient) -> None:
    """calidad_datos (hallazgo 13, pantalla tecnico) no sale en ninguna lista (D§3)."""
    listed = {h["id"] for h in api.get(f"{API}/sedes/1/fallas").json()}
    listed |= {h["id"] for h in api.get(f"{API}/sedes/1/plata").json()["hallazgos"]}
    listed |= {a["hallazgo_id"] for a in api.get(f"{API}/sedes/1/acciones").json()}
    assert 13 not in listed
    evidence = api.get(f"{API}/sedes/1/evidencia/13").json()
    assert [s["nombre"] for s in evidence["series"]] == [
        "Emergencia",
        "Tienda",
        "Aire acondicionado",
    ]


def test_plano_matches_example(api: TestClient) -> None:
    """Cada elemento de ejemplos_api/plano.json sale igual en /plano (plano.json de B8)."""
    response = api.get(f"{API}/sedes/1/plano")
    assert response.status_code == 200
    elements = Plano.model_validate(response.json()).elementos
    got = {e["id"]: e for e in response.json()["elementos"]}
    assert len(got) == len(elements)  # los id no se repiten
    for item in example("plano.json")["elementos"]:
        assert got[item["id"]] == item, item["id"]


# --- Errores -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    ["/sedes/99", "/sedes/99/plata", "/sedes/99/fallas", "/sedes/99/acciones", "/sedes/99/plano"],
)
def test_unknown_site(api: TestClient, path: str) -> None:
    response = api.get(f"{API}{path}")
    assert response.status_code == 404
    assert response.json() == {"error": "No encontramos esa sede."}


def test_unknown_finding(api: TestClient) -> None:
    response = api.get(f"{API}/sedes/1/evidencia/999")
    assert response.status_code == 404
    assert response.json() == {"error": "No encontramos ese hallazgo en esta sede."}


def test_not_implemented_routes_are_clear(api: TestClient) -> None:
    """POST /sedes (B15) y el chat (B16) aún no existen: error simple, sin IA."""
    assert api.post(f"{API}/sedes").json() == {"error": "Esta acción no está permitida aquí."}
    assert api.post(f"{API}/sedes/1/chat").status_code == 404


# --- Orden y sede en proceso con datos sintéticos -----------------------------------


@pytest.fixture
def synthetic(tmp_path: Path) -> Iterator[tuple[TestClient, Session]]:
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 's.db').as_posix()}",
        data_dir=tmp_path,
    )
    engine = build_engine(settings.database_url)
    create_tables(engine)
    with Session(engine) as session:
        yield make_client(engine, settings), session
    engine.dispose()


def add_finding(session: Session, site_id: int, soles: float | None, screen: Screen) -> Finding:
    finding = Finding(
        sede_id=site_id,
        detector="prueba",
        pantalla=screen,
        soles_mes=soles,
        certeza=FindingCertainty.CONFIRMED,
        evidencia={"tipo": "barras", "titulo": "t", "unidad": "kW", "series": [], "fuente": "f"},
    )
    session.add(finding)
    session.flush()
    return finding


def test_order_of_faults_and_actions(synthetic: tuple[TestClient, Session]) -> None:
    client, session = synthetic
    site = Site(nombre="Sede A", estado=SiteStatus.READY, etapa=SiteStage.DONE)
    session.add(site)
    session.flush()
    amounts = [None, 10.0, 300.0, None, 300.0, 5.0]
    found = [add_finding(session, site.id, a, Screen.FAULTS) for a in amounts]
    plan = [
        (Urgency.PLAN, 9000.0),
        (Urgency.THIS_MONTH, None),
        (Urgency.NOW, None),
        (Urgency.THIS_MONTH, 500.0),
        (Urgency.NOW, 100.0),
        (Urgency.NOW, 2000.0),
    ]
    for finding, (urgency, saving) in zip(found, plan, strict=True):
        session.add(
            Action(
                sede_id=site.id,
                hallazgo_id=finding.id,
                urgencia=urgency,
                ahorro_soles_anio=saving,
            )
        )
    session.commit()

    fallas = client.get(f"{API}/sedes/{site.id}/fallas").json()
    assert [h["soles_mes"] for h in fallas] == [300, 300, 10, 5, None, None]
    assert [h["id"] for h in fallas] == [3, 5, 2, 6, 1, 4]

    acciones = client.get(f"{API}/sedes/{site.id}/acciones").json()
    assert [(a["urgencia"], a["ahorro_soles_anio"]) for a in acciones] == [
        ("ya", 2000),
        ("ya", 100),
        ("ya", None),
        ("este_mes", 500),
        ("este_mes", None),
        ("planificar", 9000),
    ]
    assert all(a["que_hacer"] is None and a["costo"] is None for a in acciones)

    [summary] = client.get(f"{API}/sedes").json()
    assert summary["recuperable_anio"] == 9000 + 500 + 100 + 2000
    assert summary["fallas"] == 6


def test_site_list_order_and_processing_site(synthetic: tuple[TestClient, Session]) -> None:
    client, session = synthetic
    processing = Site(nombre="Nueva")
    ready = Site(nombre="Lista", estado=SiteStatus.READY, etapa=SiteStage.DONE)
    session.add_all([processing, ready])
    session.flush()
    finding = add_finding(session, ready.id, None, Screen.FAULTS)
    session.add(
        Action(
            sede_id=ready.id, hallazgo_id=finding.id, urgencia=Urgency.NOW, ahorro_soles_anio=10.4
        )
    )
    session.commit()

    sites = client.get(f"{API}/sedes").json()
    assert [s["nombre"] for s in sites] == ["Lista", "Nueva"]
    assert sites[0]["recuperable_anio"] == 10
    assert sites[1] == {
        "id": processing.id,
        "nombre": "Nueva",
        "estado": "procesando",
        "gasto_mensual_promedio": None,
        "recuperable_anio": 0,
        "fallas": 0,
    }

    detail = client.get(f"{API}/sedes/{processing.id}").json()
    assert detail["etapa"] == "consumo" and detail["periodo"] is None
    for path in ("plata", "fallas", "acciones", "plano", f"evidencia/{finding.id}"):
        response = client.get(f"{API}/sedes/{processing.id}/{path}")
        assert response.status_code == 409
        assert response.json() == {"error": "La sede todavía se está procesando."}

    # Un hallazgo de otra sede no se muestra.
    assert client.get(f"{API}/sedes/{ready.id}/evidencia/{finding.id}").status_code == 200
    other = Site(nombre="Otra", estado=SiteStatus.READY, etapa=SiteStage.DONE)
    session.add(other)
    session.commit()
    assert client.get(f"{API}/sedes/{other.id}/evidencia/{finding.id}").status_code == 404
