"""Detectores de B11 (D§6, R8, CA8.3, CA5.1–CA5.3): equipos_en_paralelo, plano_vs_real,
sin_medir y calidad_datos."""

import dataclasses

import pandas as pd
import pytest

from app.models.enums import (
    ChargeCategory,
    Currency,
    FindingCertainty,
    PowerUnit,
    Screen,
    Urgency,
)
from app.services.billing.models import BillData, ChargeData
from app.services.detectors import REGISTRY, SedeContext
from app.services.detectors.calidad_datos import CalidadDatos
from app.services.detectors.equipos_en_paralelo import EquiposEnParalelo
from app.services.detectors.plano_vs_real import PlanoVsReal, round_measured
from app.services.detectors.sin_medir import SinMedir
from app.services.ingestion.ingest import MeterInfo
from app.services.plan.linking import MeterRef
from app.services.plan.models import (
    Magnitude,
    PlanElementRead,
    PlanFigure,
    PlanReadout,
    PlanSheet,
    ReadType,
)
from app.services.plan.processed import build_plan


def test_registry_order() -> None:
    """Los nuevos van al final: los ids de los 9 anteriores no cambian."""
    assert [d.id for d in REGISTRY[9:]] == [
        "equipos_en_paralelo",
        "plano_vs_real",
        "sin_medir",
        "calidad_datos",
    ]


# --- equipos_en_paralelo (CA8.3) ------------------------------------------------------


@pytest.fixture(scope="module")
def parallel(salaverry: SedeContext) -> dict:
    [finding] = EquiposEnParalelo().run(salaverry)
    return finding.model_dump()


def test_chillers_run_together_far_from_design(parallel: dict) -> None:
    datos = parallel["datos"]
    assert datos["equipos"] == ["Chiller 1", "Chiller 2"]
    assert datos["tablero"] == "TG-TR2"
    assert datos["intervalos"] == 8702
    assert datos["porcentaje_juntos"] == pytest.approx(82.31, abs=0.01)
    assert datos["promedios_kw"] == pytest.approx([89.24, 77.40], abs=0.01)
    assert datos["potencias_diseno_kw"] == [275.0, 275.0]
    assert datos["porcentajes_diseno"] == pytest.approx([32.45, 28.15], abs=0.01)


def test_parallel_certainty_and_action(parallel: dict) -> None:
    assert parallel["pantalla"] == Screen.ACTIONS
    assert parallel["soles_mes"] is None
    assert parallel["certeza"] == FindingCertainty.PROBABLE
    accion = parallel["accion"]
    assert accion["urgencia"] == Urgency.THIS_MONTH
    assert accion["que_hacer"] == (
        "Prueba usar solo uno de estos equipos cuando hay poca carga: "
        "Equipo de frío 1 y Equipo de frío 2"
    )
    assert accion["quien"] == "Mantenimiento"
    assert accion["ahorro_soles_anio"] is None


def test_parallel_evidence_by_store_hour(parallel: dict) -> None:
    evidence = parallel["evidencia"]
    assert evidence["tipo"] == "serie"
    names = [s["nombre"] for s in evidence["series"]]
    assert names == ["Equipo de frío 1", "Equipo de frío 2", "Capacidad de cada uno según el plano"]
    assert [p["x"] for p in evidence["series"][0]["puntos"]][0] == "09:00"
    assert len(evidence["series"][0]["puntos"]) == 12


# --- plano_vs_real ---------------------------------------------------------------------


@pytest.fixture(scope="module")
def plan_vs_real(salaverry: SedeContext) -> dict:
    [finding] = PlanoVsReal().run(salaverry)
    return finding.model_dump()


def test_oversized_elements(plan_vs_real: dict) -> None:
    elements = {
        e["elemento"]: (e["valor_diseno"], e["valor_medido"])
        for e in plan_vs_real["evidencia"]["elementos"]
    }
    assert elements == {
        "Tablero general de la tienda": (602.81, 154.0),
        "Tablero general del aire acondicionado": (1005.47, 393.9),
        "Tablero general de emergencia": (237.39, 74.0),
        "Bombas de agua helada principales": (33.57, 16.4),
        "Equipo que reparte el aire frío 1": (55.95, 21.4),
        "Equipo que reparte el aire frío 2": (55.95, 19.7),
        "Subtablero del aire acondicionado": (81.6, 18.9),
        "Alumbrado del cuarto piso": (86.0, 37.5),
        "Alumbrado del tercer piso": (86.0, 38.4),
        "Fuerza de emergencia": (104.75, 29.6),
    }


def test_compared_but_not_oversized(plan_vs_real: dict) -> None:
    compared = {c["codigo"]: c for c in plan_vs_real["datos"]["comparados"]}
    assert len(compared) == 16
    assert compared["Chiller 1"]["maximo_kw"] == pytest.approx(191.491, abs=0.001)
    assert compared["Chiller 2"]["maximo_kw"] == pytest.approx(193.874, abs=0.001)
    assert "Chiller 1" not in plan_vs_real["datos"]["sobredimensionados"]


def test_plan_vs_real_certainty_and_action(plan_vs_real: dict) -> None:
    assert plan_vs_real["soles_mes"] is None
    assert plan_vs_real["certeza"] == FindingCertainty.PROBABLE
    assert plan_vs_real["nota_certeza"] == (
        "El plano trae cifras por confirmar en: Tablero general de la tienda, Tablero general "
        "del aire acondicionado, Tablero general de emergencia y Subtablero del aire "
        "acondicionado."
    )
    assert plan_vs_real["accion"]["urgencia"] == Urgency.PLAN
    assert plan_vs_real["evidencia"]["fuente"] == (
        "Plano eléctrico (hoja IE-02) y consumo de Zeia, abril a septiembre de 2026"
    )


@pytest.mark.parametrize(
    ("value", "expected"), [(393.887, 393.9), (154.05, 154.1), (74.034, 74.0), (0.25, 0.3)]
)
def test_round_measured_half_up(value: float, expected: float) -> None:
    assert round_measured(value) == expected


def test_detectors_with_plan_need_a_plan(salaverry: SedeContext) -> None:
    without_plan = dataclasses.replace(salaverry, plan=None)
    assert EquiposEnParalelo().run(without_plan) == []
    assert PlanoVsReal().run(without_plan) == []


# --- sin_medir (CA5.3) -----------------------------------------------------------------


@pytest.fixture(scope="module")
def unmeasured(salaverry: SedeContext) -> dict:
    [finding] = SinMedir().run(salaverry)
    return finding.model_dump()


def test_unmeasured_share(unmeasured: dict) -> None:
    datos = unmeasured["datos"]
    assert datos["porcentaje_sin_medir"] == pytest.approx(17.56, abs=0.01)
    by_month = {m["mes"]: m["porcentaje_sin_medir"] for m in datos["por_mes"]}
    assert by_month == pytest.approx(
        {
            "2026-04": 17.26,
            "2026-05": 18.07,
            "2026-06": 18.79,
            "2026-07": 16.46,
            "2026-08": 17.56,
            "2026-09": 17.09,
        },
        abs=0.01,
    )
    assert datos["meses_sin_dato"] == []


def test_measured_covers_81_to_84_percent_each_month(unmeasured: dict) -> None:
    """CA5.3."""
    for month in unmeasured["datos"]["por_mes"]:
        assert 81 <= month["porcentaje_medido"] <= 84, month["mes"]


def test_unmeasured_amount_is_the_same_as_money_screen(unmeasured: dict) -> None:
    # El mismo "Sin medir" de reparto_por_area (CA6.1: S/ 23 665 al mes).
    assert unmeasured["soles_mes"] == pytest.approx(23665.28, abs=0.01)
    assert unmeasured["certeza"] == FindingCertainty.CONFIRMED
    accion = unmeasured["accion"]
    assert accion["urgencia"] == Urgency.PLAN
    assert accion["costo"] is None and accion["ahorro_soles_anio"] is None
    assert unmeasured["evidencia"]["unidad"] == "kWh"


# --- calidad_datos (CA5.1, CA5.2) ------------------------------------------------------


@pytest.fixture(scope="module")
def quality(salaverry: SedeContext) -> dict:
    [finding] = CalidadDatos().run(salaverry)
    return finding.model_dump()


def test_quality_is_technical_without_action(quality: dict) -> None:
    assert quality["pantalla"] == Screen.TECHNICAL
    assert quality["accion"] is None
    assert quality["soles_mes"] is None


def test_quality_cleaning_results(quality: dict) -> None:
    datos = quality["datos"]
    assert datos["filas_repetidas_eliminadas"] == 795
    [pair] = datos["medidores_duplicados"]
    assert (pair["duplicado"], pair["original"]) == ("Red normal", "Llave General TGE-TR1")
    assert {(c["mes"], c["columna"]) for c in datos["contadores_no_confiables"]} == {
        ("2026-04", "kvarh"),
        ("2026-05", "kvarh"),
        ("2026-06", "kvarh"),
    }
    assert datos["medidores_casi_en_cero"] == ["Red de emergencia"]
    assert datos["medidores_sin_unir_al_plano"] == ["Red de emergencia", "Red normal"]
    assert [b["banco"] for b in datos["bancos_no_evaluados"]] == ["BC-TG-TR1"]


def test_quality_groups(quality: dict) -> None:
    groups = {g["medidor_general"]: g for g in quality["datos"]["grupos"]}
    assert groups["TG-TR2 (TF-AA)"]["estado"] == "completo"
    assert groups["TG-TR2 (TF-AA)"]["porcentaje_hijos"] == pytest.approx(99.6, abs=0.05)
    assert groups["Llave general TG-TR1"]["estado"] == "suma_de_mas"
    assert groups["Llave general TG-TR1"]["porcentaje_hijos"] == pytest.approx(108.3, abs=0.05)
    by_month = groups["Llave general TG-TR1"]["por_mes"].values()
    assert 102 <= min(by_month) and max(by_month) <= 113
    assert groups["Llave General TGE-TR1"]["estado"] == "incompleto"
    assert quality["evidencia"]["tipo"] == "barras"
    assert len(quality["evidencia"]["series"]) == 3


# --- Casos sintéticos -------------------------------------------------------------------

TS = pd.date_range("2030-01-01", periods=2 * 96, freq="15min")
STORE = (TS.hour >= 9) & (TS.hour < 21)


def _plan(designs: tuple[float, float], kind: ReadType = ReadType.EQUIPMENT) -> PlanReadout:
    sheet = PlanSheet(
        archivo="h1", codigo="L1", titulo=None, es_unifilar_general=True, otra_obra=False
    )
    elements = [
        PlanElementRead(
            codigo="G1",
            nombre_plano="G1",
            nombre="General",
            tipo=ReadType.BOARD,
            padre=None,
            lamina="L1",
            cifras=[PlanFigure(magnitud=Magnitude.MAX_DEMAND_KW, valor=1000.0, donde="t")],
        )
    ]
    for code, design in zip(("EQA", "EQB"), designs, strict=True):
        elements.append(
            PlanElementRead(
                codigo=code,
                nombre_plano=code,
                nombre=f"Equipo {code}",
                tipo=kind,
                padre="G1",
                lamina="L1",
                cifras=[PlanFigure(magnitud=Magnitude.POWER_KW, valor=design, donde="t")],
            )
        )
    return PlanReadout(laminas=[sheet], elementos=elements)


def _context(
    *,
    kw: tuple[float, float] = (50.0, 40.0),
    designs: tuple[float, float] = (200.0, 200.0),
    kind: ReadType = ReadType.EQUIPMENT,
    general_kwh: float | None = 900.0,
    billed_mwh: float = 1.0,
) -> SedeContext:
    """Un general (G1) con dos equipos (EQA, EQB) que marcan `kw` en horario de tienda."""
    meters = [
        MeterInfo("G1", "G1", PowerUnit.KW, None, True, None, True, 50.0),
        MeterInfo("EQA", "G1", PowerUnit.KW, None, False, "G1", False, 25.0),
        MeterInfo("EQB", "G1", PowerUnit.KW, None, False, "G1", False, 25.0),
    ]
    rows = []
    for ts, open_ in zip(TS, STORE, strict=True):
        a, b = kw if open_ else (1.0, 1.0)
        rows += [("EQA", ts, a, 0.0, 15), ("EQB", ts, b, 0.0, 15), ("G1", ts, a + b, 0.0, 15)]
    consumption = pd.DataFrame(rows, columns=["meter", "ts", "kw", "kvar", "muestras"])
    energy = pd.DataFrame(
        [("G1", "2030-01", general_kwh, 0.0)], columns=["meter", "mes", "kwh", "kvarh"]
    )
    bill = BillData(
        mes="2030-01",
        energia_mwh=billed_mwh,
        cargos=[
            ChargeData(
                concepto="Energía",
                categoria=ChargeCategory.ENERGY,
                monto=100.0,
                moneda=Currency.PEN,
            )
        ],
        total_usd=0.0,
        total_pen=118.0,
    )
    plan = build_plan(_plan(designs, kind), [MeterRef(m.name) for m in meters])
    return SedeContext(meters, consumption, energy, [bill], exchange_rate=3.45, plan=plan)


def test_parallel_pair_found() -> None:
    [finding] = EquiposEnParalelo().run(_context())
    assert finding.datos["porcentaje_juntos"] == pytest.approx(100.0)
    assert finding.datos["porcentajes_diseno"] == pytest.approx([25.0, 20.0])


def test_parallel_not_together() -> None:
    assert EquiposEnParalelo().run(_context(kw=(50.0, 10.0))) == []


def test_parallel_near_design_is_not_a_finding() -> None:
    # 50 de 100 = 50 % ≥ 40 %.
    assert EquiposEnParalelo().run(_context(designs=(100.0, 200.0))) == []


def test_parallel_only_equipment() -> None:
    assert EquiposEnParalelo().run(_context(kind=ReadType.BOARD)) == []


def test_plan_vs_real_only_above_twice() -> None:
    # Diseño 200; máximos 50 y 120: solo EQA pasa de 2 ×; G1 (1 000 frente a 170) también.
    [finding] = PlanoVsReal().run(_context(kw=(50.0, 120.0)))
    assert finding.datos["sobredimensionados"] == ["G1", "EQA"]
    assert finding.certeza == FindingCertainty.CONFIRMED
    assert finding.nota_certeza is None


def test_unmeasured_below_threshold() -> None:
    assert SinMedir().run(_context(general_kwh=950.0)) == []  # 5 % sin medir


def test_unmeasured_month_without_counter_is_skipped() -> None:
    assert SinMedir().run(_context(general_kwh=None)) == []


def test_unmeasured_found() -> None:
    [finding] = SinMedir().run(_context(general_kwh=800.0))
    assert finding.datos["porcentaje_sin_medir"] == pytest.approx(20.0)


def test_clean_site_has_no_quality_finding() -> None:
    assert CalidadDatos().run(_context()) == []
