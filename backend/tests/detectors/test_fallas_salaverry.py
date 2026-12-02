"""Detectores de fallas (B10) con los valores de Salaverry."""

import pytest

from app.models.enums import FindingCertainty, Screen, Urgency
from app.services.detectors import REGISTRY, SedeContext
from app.services.detectors.base import months_text
from app.services.detectors.cobro_vad import CobroVad, is_peak_vad_charge
from app.services.detectors.equipo_apagado import EquipoApagado
from app.services.detectors.limite_contrato import LimiteContrato
from app.services.detectors.noches_anomalas import NochesAnomalas


def test_fault_detectors_are_registered() -> None:
    fault_ids = [d.id for d in REGISTRY if d.pantalla == Screen.FAULTS]
    assert fault_ids == [
        "equipo_apagado",
        "noches_anomalas",
        "limite_contrato",
        "cobro_vad",
        "banco_condensadores",
    ]


# --- equipo_apagado (CA7.2) -----------------------------------------------------------

CHILLER_2_DAYS = [
    "2026-05-01",
    "2026-05-02",
    "2026-05-10",
    "2026-08-01",
    "2026-08-02",
    "2026-08-03",
    "2026-08-04",
    "2026-08-08",
    "2026-08-09",
    "2026-08-15",
    "2026-08-16",
    "2026-08-17",
    "2026-08-18",
    "2026-08-19",
]


def test_only_chiller_2_is_switched_off_14_days(salaverry: SedeContext) -> None:
    [finding] = EquipoApagado().run(salaverry)
    assert finding.datos["medidor"] == "Chiller 2"
    assert finding.datos["dias_apagado"] == CHILLER_2_DAYS
    assert finding.soles_mes is None
    assert finding.certeza == FindingCertainty.CONFIRMED


def test_switched_off_evidence_is_never_negative(salaverry: SedeContext) -> None:
    """El sensor marca -0,28 kW el 18 de agosto: se muestra 0, y la detección no cambia."""
    raw = salaverry.kw_wide["Chiller 2"]
    store = raw[raw.index.hour.isin(salaverry.schedule.store_hours)]
    assert store.groupby(store.index.date).mean().min() < 0  # el dato crudo sí es negativo
    [finding] = EquipoApagado().run(salaverry)
    points = [p["y"] for serie in finding.evidencia["series"] for p in serie["puntos"]]
    assert min(points) >= 0
    off = finding.datos["promedio_dias_apagado_kw"]
    assert list(off) == CHILLER_2_DAYS
    assert all(value == 0 for value in off.values())
    assert finding.datos["dias_apagado"] == CHILLER_2_DAYS
    assert finding.datos["consumo_tipico_kw"] == pytest.approx(83.699, abs=1e-3)


def test_switched_off_action(salaverry: SedeContext) -> None:
    [finding] = EquipoApagado().run(salaverry)
    assert finding.accion is not None
    assert finding.accion.que_hacer == "Pide a mantenimiento revisar por qué se apaga Chiller 2"
    assert finding.accion.quien == "Mantenimiento"
    assert finding.accion.urgencia == Urgency.THIS_MONTH
    assert finding.accion.ahorro_soles_anio is None


def test_small_equipment_with_a_low_day_is_ignored(salaverry: SedeContext) -> None:
    """SUBTD TG-TR2 tiene un día bajo, pero su consumo típico es 11,6 kW (< 20)."""
    store = salaverry.kw_wide[salaverry.kw_wide.index.hour.isin(salaverry.schedule.store_hours)]
    sub = store["SUBTD TG-TR2 (TF-AA1)"]
    typical = sub.groupby(sub.index.date).mean().median()
    assert typical == pytest.approx(11.6, abs=0.05)
    assert [f.datos["medidor"] for f in EquipoApagado().run(salaverry)] == ["Chiller 2"]


# --- noches_anomalas (CA7.3) ----------------------------------------------------------


@pytest.fixture(scope="module")
def nights(salaverry: SedeContext) -> dict:
    [finding] = NochesAnomalas().run(salaverry)
    return finding.model_dump()


def test_night_statistics(nights: dict) -> None:
    data = nights["datos"]
    assert data["horario_cerrado"] == [(23, 8)]
    assert data["noches_validas"] == 183
    assert data["mediana_kw"] == pytest.approx(37.3, abs=0.05)
    assert data["percentil_10_kw"] == pytest.approx(7.3, abs=0.05)
    assert data["cantidad_anomalas"] == 28
    assert data["peor_noche"]["noche"] == "2026-05-18"
    assert data["peor_noche"]["kw"] == pytest.approx(153.7, abs=0.05)


@pytest.mark.parametrize(
    ("mes", "expected"), [("2026-07", 2_544), ("2026-08", 2_793), ("2026-09", 1_909)]
)
def test_night_savings_per_month(nights: dict, mes: str, expected: float) -> None:
    assert nights["datos"]["ahorro_por_mes"][mes] == pytest.approx(expected, abs=1)


def test_night_savings_average_and_action(nights: dict) -> None:
    assert nights["datos"]["meses_ahorro"] == ["2026-07", "2026-08", "2026-09"]
    assert nights["soles_mes"] == pytest.approx(2_415, rel=0.01)
    action = nights["accion"]
    assert action["que_hacer"] == "Revisa qué queda prendido con la tienda cerrada"
    assert action["quien"] == "Mantenimiento"
    assert action["urgencia"] == Urgency.NOW
    assert action["ahorro_soles_anio"] == pytest.approx(nights["soles_mes"] * 12)
    assert action["ahorro_soles_anio"] == pytest.approx(29_000, rel=0.01)  # CA8.1


def test_night_note_is_built_from_data(nights: dict) -> None:
    assert nights["nota_certeza"] == (
        "El ahorro es el máximo posible: supone que cada noche quede como las mejores "
        "(unos 7 kW). Desde julio ya pasa en 1 de cada 3 noches."
    )


def test_good_nights_share_per_month(nights: dict) -> None:
    share = nights["datos"]["porcentaje_noches_buenas_por_mes"]
    assert share["2026-07"] == pytest.approx(35.5, abs=0.1)
    assert share["2026-08"] == pytest.approx(38.7, abs=0.1)
    assert share["2026-09"] == pytest.approx(27.6, abs=0.1)
    assert share["2026-04"] == 0.0


# --- limite_contrato (CA7.4) ----------------------------------------------------------


def test_contract_limit_off_peak_june_and_september(salaverry: SedeContext) -> None:
    [finding] = LimiteContrato().run(salaverry)
    near = [
        (r["mes"], r["horario"], r["demanda_kw"], round(r["porcentaje"], 1))
        for r in finding.datos["cerca_del_limite"]
    ]
    assert near == [
        ("2026-06", "fuera_punta", 667.90, 97.4),
        ("2026-09", "fuera_punta", 676.52, 98.6),
    ]
    assert finding.soles_mes is None


def test_peak_demand_never_reaches_95_percent(salaverry: SedeContext) -> None:
    [finding] = LimiteContrato().run(salaverry)
    peak = [r for r in finding.datos["por_mes"] if r["horario"] == "punta"]
    highest = max(peak, key=lambda r: r["porcentaje"])
    assert (highest["mes"], highest["demanda_kw"]) == ("2026-07", 610.39)
    assert highest["porcentaje"] == pytest.approx(89.0, abs=0.05)


def test_contract_limit_action(salaverry: SedeContext) -> None:
    [finding] = LimiteContrato().run(salaverry)
    assert finding.accion is not None
    assert finding.accion.que_hacer == (
        "Evalúa con tu proveedor si conviene ampliar la potencia contratada"
    )
    assert finding.accion.quien == "Gerencia"
    assert finding.accion.urgencia == Urgency.THIS_MONTH


# --- cobro_vad (CA7.5) ----------------------------------------------------------------


@pytest.fixture(scope="module")
def vad(salaverry: SedeContext) -> dict:
    [finding] = CobroVad().run(salaverry)
    return finding.model_dump()


@pytest.mark.parametrize(
    ("mes", "real_kw", "percent", "soles"),
    [("2026-04", 559.46, 15.6, 1_575.28), ("2026-05", 589.44, 9.8, 1_054.13)],
)
def test_network_charge_over_measured(
    vad: dict, mes: str, real_kw: float, percent: float, soles: float
) -> None:
    month = next(r for r in vad["datos"]["por_mes"] if r["mes"] == mes)
    assert month["kw_cobrados"] == 647.0
    assert month["demanda_max_punta_kw"] == real_kw
    assert month["diferencia_porcentaje"] == pytest.approx(percent, abs=0.05)
    assert month["cobrado_de_mas_soles"] == pytest.approx(soles, abs=0.01)


def test_network_charge_totals(vad: dict) -> None:
    assert vad["datos"]["meses_afectados"] == ["2026-04", "2026-05"]
    assert vad["datos"]["total_cobrado_de_mas_soles"] == pytest.approx(2_629.41, abs=0.01)
    assert vad["soles_mes"] == pytest.approx(1_314.71, abs=0.01)
    assert vad["certeza"] == FindingCertainty.PROBABLE


def test_other_months_are_under_5_percent(vad: dict) -> None:
    others = [r for r in vad["datos"]["por_mes"] if r["mes"] not in ("2026-04", "2026-05")]
    assert len(others) == 4
    assert all(r["diferencia_porcentaje"] < 5 for r in others)


def test_network_charge_action(vad: dict) -> None:
    action = vad["accion"]
    assert action["costo"] == "Sin costo (reclamo)"
    assert action["que_hacer"] == "Pide a tu proveedor que revise el cobro de abril y mayo"
    assert action["quien"] == "Gerencia"
    assert action["urgencia"] == Urgency.THIS_MONTH
    assert action["ahorro_soles_anio"] is None


@pytest.mark.parametrize(
    ("concepto", "expected"),
    [
        ("VAD - Horas Punta", True),
        ("Cargo VAD HP", True),
        ("VAD - Horas Fuera de Punta", False),
        ("VAD HFP", False),
        ("Potencia HP", False),
    ],
)
def test_peak_vad_charge_words(concepto: str, expected: bool) -> None:
    assert is_peak_vad_charge(concepto) is expected


def test_months_text() -> None:
    assert months_text(["2026-05", "2026-04"]) == "abril y mayo"
    assert months_text(["2026-04"]) == "abril"
    assert months_text(["2026-04", "2026-05", "2026-06"]) == "abril, mayo y junio"
