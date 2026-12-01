"""Los ejemplos de specs/ejemplos_api/ cumplen el contrato de D§8 y traen las cifras reales."""

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter

from app.config import BACKEND_DIR
from app.models.enums import Screen
from app.schemas.base import ErrorRespuesta
from app.schemas.chat import ChatPedido, ChatRespuesta
from app.schemas.evidencia import EVIDENCIA
from app.schemas.hallazgos import Accion, Hallazgo
from app.schemas.health import HealthResponse
from app.schemas.plano import Plano
from app.schemas.plata import Plata
from app.schemas.sedes import SedeCreada, SedeDetalle, SedeResumen
from app.services.areas import AreaName, area_for, load_areas
from app.services.billing import cost_by_type, round_soles, total_in_soles
from app.services.billing.processed import load_bills
from app.services.detectors import REGISTRY, HallazgoData, SedeContext
from app.services.ingestion.processed import load_processed
from app.services.plan.processed import load_plan

EXAMPLES_DIR = BACKEND_DIR.parent / "specs" / "ejemplos_api"
PROCESSED_DIR = BACKEND_DIR.parent / "data" / "procesado" / "salaverry"

# Cada archivo de ejemplo con el modelo de D§8 que debe cumplir.
SCHEMAS: dict[str, TypeAdapter[Any]] = {
    "health.json": TypeAdapter(HealthResponse),
    "sedes.json": TypeAdapter(list[SedeResumen]),
    "sedes_crear.json": TypeAdapter(SedeCreada),
    "sede.json": TypeAdapter(SedeDetalle),
    "plata.json": TypeAdapter(Plata),
    "fallas.json": TypeAdapter(list[Hallazgo]),
    "acciones.json": TypeAdapter(list[Accion]),
    "evidencia_serie.json": EVIDENCIA,
    "evidencia_barras.json": EVIDENCIA,
    "evidencia_recibo.json": EVIDENCIA,
    "evidencia_plano.json": EVIDENCIA,
    "plano.json": TypeAdapter(Plano),
    "chat_pedido.json": TypeAdapter(ChatPedido),
    "chat_respuesta.json": TypeAdapter(ChatRespuesta),
    "error.json": TypeAdapter(ErrorRespuesta),
}


def load(name: str) -> Any:
    return json.loads((EXAMPLES_DIR / name).read_text(encoding="utf-8"))


def test_every_example_has_a_schema() -> None:
    files = {path.name for path in EXAMPLES_DIR.glob("*.json")}
    assert files == set(SCHEMAS)


@pytest.mark.parametrize("name", sorted(SCHEMAS))
def test_example_matches_contract(name: str) -> None:
    SCHEMAS[name].validate_python(load(name))


def test_each_evidence_file_has_its_type() -> None:
    for kind in ("serie", "barras", "recibo", "plano"):
        assert load(f"evidencia_{kind}.json")["tipo"] == kind


def test_extra_field_is_rejected() -> None:
    data = load("acciones.json")[0] | {"campo_nuevo": 1}
    with pytest.raises(ValueError):
        TypeAdapter(Accion).validate_python(data)


# --- Cifras reales ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def salaverry() -> SedeContext:
    return SedeContext.from_processed(
        load_processed(PROCESSED_DIR),
        load_bills(PROCESSED_DIR),
        exchange_rate=3.45,
        plan=load_plan(PROCESSED_DIR),
    )


@pytest.fixture(scope="module")
def findings(salaverry: SedeContext) -> dict[int, HallazgoData]:
    """Hallazgos con los ids del README: 1 a 13 en el orden del registro."""
    found = [f for detector in REGISTRY for f in detector.run(salaverry)]
    return dict(enumerate(found, start=1))


def soles(value: float | None) -> int | None:
    return None if value is None else round_soles(value)


def test_plata_numbers(salaverry: SedeContext, findings: dict[int, HallazgoData]) -> None:
    plata = load("plata.json")
    grand = sum(total_in_soles(b, salaverry.exchange_rate) for b in salaverry.bills)
    assert plata["total_periodo"] == round_soles(grand)
    assert plata["promedio_mensual"] == round_soles(grand / len(salaverry.bills))
    for row, bill in zip(plata["por_mes"], salaverry.bills, strict=True):
        cost = cost_by_type(bill, salaverry.exchange_rate).rounded()
        assert row == {"mes": bill.mes} | asdict(cost)

    reparto = next(f for f in findings.values() if f.detector == "reparto_por_area")
    areas = load_areas(PROCESSED_DIR)
    expected = [
        {
            "area": area_for(a["area"], areas).area,
            "tablero": area_for(a["area"], areas).tablero,
            "soles_mes": round_soles(a["soles_mes"]),
            "porcentaje": round_soles(a["porcentaje"]),
        }
        for a in reparto.datos["por_area"]
    ]
    assert plata["por_area"] == expected

    money = [
        i
        for i, f in findings.items()
        if f.pantalla == Screen.MONEY and f.detector != "reparto_por_area"
    ]
    assert [h["id"] for h in plata["hallazgos"]] == money
    for h in plata["hallazgos"]:
        assert h["detector"] == findings[h["id"]].detector
        assert h["soles_mes"] == soles(findings[h["id"]].soles_mes)


def test_fallas_numbers(findings: dict[int, HallazgoData]) -> None:
    fallas = load("fallas.json")
    faults = [i for i, f in findings.items() if f.pantalla == Screen.FAULTS]
    assert sorted(h["id"] for h in fallas) == faults
    for h in fallas:
        finding = findings[h["id"]]
        assert h["detector"] == finding.detector
        assert h["soles_mes"] == soles(finding.soles_mes)
        assert h["certeza"] == finding.certeza
        assert h["nota_certeza"] == finding.nota_certeza
    # Orden: soles_mes de mayor a menor; los null al final.
    amounts = [h["soles_mes"] for h in fallas]
    with_amount = [a for a in amounts if a is not None]
    assert amounts[: len(with_amount)] == sorted(with_amount, reverse=True)


def test_acciones_numbers(findings: dict[int, HallazgoData]) -> None:
    acciones = load("acciones.json")
    with_action = [(i, f) for i, f in findings.items() if f.accion is not None]
    assert sorted(a["hallazgo_id"] for a in acciones) == [i for i, _ in with_action]
    for action_id, (finding_id, finding) in enumerate(with_action, start=1):
        [row] = [a for a in acciones if a["id"] == action_id]
        assert row["hallazgo_id"] == finding_id
        assert row["urgencia"] == finding.accion.urgencia
        assert row["quien"] == finding.accion.quien
        assert row["ahorro_soles_anio"] == soles(finding.accion.ahorro_soles_anio)
    # Orden CA8.1: urgencia y, dentro, ahorro de mayor a menor con los null al final.
    rank = {"ya": 0, "este_mes": 1, "planificar": 2}
    keys = [
        (rank[a["urgencia"]], a["ahorro_soles_anio"] is None, -(a["ahorro_soles_anio"] or 0))
        for a in acciones
    ]
    assert keys == sorted(keys)


def test_sedes_numbers() -> None:
    [sede] = load("sedes.json")
    acciones = load("acciones.json")
    assert sede["gasto_mensual_promedio"] == load("plata.json")["promedio_mensual"]
    assert sede["recuperable_anio"] == sum(a["ahorro_soles_anio"] or 0 for a in acciones)
    assert sede["fallas"] == len(load("fallas.json"))


def test_evidence_comes_from_detectors(findings: dict[int, HallazgoData]) -> None:
    for name, finding_id in (("evidencia_serie.json", 6), ("evidencia_barras.json", 8)):
        example = load(name)
        stored = findings[finding_id].evidencia
        assert example["tipo"] == stored["tipo"]
        for ex_series, series in zip(example["series"], stored["series"], strict=True):
            assert ex_series["nombre"] == series["nombre"]
            for ex_point, point in zip(ex_series["puntos"], series["puntos"], strict=True):
                assert ex_point["x"] == point["x"]
                assert ex_point["y"] == pytest.approx(point["y"], abs=0.005)


def test_plan_evidence_comes_from_plano_vs_real(findings: dict[int, HallazgoData]) -> None:
    """evidencia_plano.json es /evidencia/11 (plano_vs_real, B11) tal cual."""
    assert findings[11].detector == "plano_vs_real"
    assert load("evidencia_plano.json") == findings[11].evidencia


def test_plan_evidence_measured_values(salaverry: SedeContext) -> None:
    measured = {e["elemento"]: e["valor_medido"] for e in load("evidencia_plano.json")["elementos"]}
    assert measured["Tablero general del aire acondicionado"] == 393.9
    assert salaverry.kw_wide["TG-TR2 (TF-AA)"].max() == pytest.approx(393.887)
    assert measured["Fuerza de emergencia"] == 29.6
    assert len(measured) == 10


# --- Nombres de áreas -------------------------------------------------------------------


def test_area_names_from_file() -> None:
    areas = load_areas(PROCESSED_DIR)
    assert area_for("TG-TR2 (TF-AA)", areas) == AreaName(
        medidor="TG-TR2 (TF-AA)", tablero="TG-TR2", area="Aire acondicionado"
    )
    assert area_for("Sin medir", areas) == AreaName(medidor=None, tablero=None, area="Sin medir")


def test_area_without_mapping_uses_meter_name(tmp_path: Path) -> None:
    assert load_areas(tmp_path) == {}
    assert area_for("Red de emergencia", {}) == AreaName(
        medidor="Red de emergencia", tablero=None, area="Red de emergencia"
    )
