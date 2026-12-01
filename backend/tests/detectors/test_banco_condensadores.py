"""Detector banco_condensadores (B10b, D§6, CA7.1)."""

import dataclasses

import pandas as pd
import pytest

from app.models.enums import ChargeCategory, Currency, FindingCertainty, PowerUnit, Urgency
from app.services.billing.models import BillData, ChargeData
from app.services.detectors import REGISTRY, SedeContext
from app.services.detectors.banco_condensadores import BancoCondensadores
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

# --- Salaverry (CA7.1) ------------------------------------------------------------------


@pytest.fixture(scope="module")
def bank(salaverry: SedeContext) -> dict:
    [finding] = BancoCondensadores().run(salaverry)
    return finding.model_dump()


def test_keeps_its_place_in_registry() -> None:
    """Hallazgo 9: los detectores de B11 van después (D§6, orden del registro)."""
    assert REGISTRY[8].id == "banco_condensadores"
    assert len(REGISTRY) == 13


def test_air_conditioning_bank_underperforms(bank: dict) -> None:
    datos = bank["datos"]
    assert datos["banco"] == "BC-TG-TR2"
    assert datos["medidor_general"] == "TG-TR2 (TF-AA)"
    assert len(datos["medidores_hijos"]) == 8
    assert datos["factor_potencia"] == pytest.approx(0.82, abs=0.005)
    assert 55 <= datos["compensacion_mediana_kvar"] <= 65
    assert datos["compensacion_mediana_kvar"] == pytest.approx(59.516)
    assert datos["intervalos"] == 8687
    assert datos["porcentaje_capacidad"] == pytest.approx(46.14, abs=0.01)


def test_capacity_uses_lowest_figure_and_explains_it(bank: dict) -> None:
    assert bank["datos"]["capacidad_kvar"] == 129.0
    assert bank["datos"]["cifras_plano_kvar"] == [220.8, 216.0, 129.0]
    assert bank["datos"]["cifras_distintas"] is True
    assert bank["certeza"] == FindingCertainty.CONFIRMED
    assert bank["nota_certeza"] == (
        "Rendimiento medido; la causa la confirma mantenimiento. El plano da cifras "
        "distintas para el tamaño del equipo (220,8, 216 y 129); usamos la menor, 129."
    )


@pytest.mark.parametrize(
    ("mes", "expected"),
    [
        ("2026-04", 1354.63),
        ("2026-05", 1431.53),
        ("2026-06", 1525.85),
        ("2026-07", 1307.96),
        ("2026-08", 945.84),
        ("2026-09", 1151.82),
    ],
)
def test_fine_per_month(bank: dict, mes: str, expected: float) -> None:
    assert bank["datos"]["multa_por_mes"][mes] == pytest.approx(expected, abs=0.005)


def test_amount_and_action(bank: dict) -> None:
    assert bank["soles_mes"] == pytest.approx(1286.2708)
    accion = bank["accion"]
    assert accion["urgencia"] == Urgency.NOW
    assert accion["quien"] == "Mantenimiento"
    assert accion["costo"] == "Bajo (revisión)"
    assert accion["ahorro_soles_anio"] == pytest.approx(1286.2708 * 12)


def test_store_bank_is_not_evaluated(bank: dict) -> None:
    [skipped] = bank["datos"]["no_evaluados"]
    assert skipped["banco"] == "BC-TG-TR1"


def test_evidence_by_store_hour(bank: dict) -> None:
    evidence = bank["evidencia"]
    assert evidence["tipo"] == "serie"
    names = [s["nombre"] for s in evidence["series"]]
    assert names == ["Piden los equipos", "Compensa hoy", "Tamaño según el plano"]
    assert [p["x"] for p in evidence["series"][0]["puntos"]][0] == "09:00"
    assert len(evidence["series"][0]["puntos"]) == 12


def test_without_plan_is_not_evaluated(salaverry: SedeContext) -> None:
    assert BancoCondensadores().run(dataclasses.replace(salaverry, plan=None)) == []


# --- Casos sintéticos -------------------------------------------------------------------

DAYS = pd.date_range("2030-01-01", periods=2 * 96, freq="15min")


def _readout(capacities: tuple[float, float]) -> PlanReadout:
    elements = []
    for board, capacity in zip(("G1", "G2"), capacities, strict=True):
        elements.append(
            PlanElementRead(
                codigo=board,
                nombre_plano=board,
                nombre=board,
                tipo=ReadType.BOARD,
                padre=None,
                lamina="L1",
            )
        )
        elements.append(
            PlanElementRead(
                codigo=None,
                nombre_plano=f"Banco {board}x",
                nombre=f"Banco {board}x",
                tipo=ReadType.CAPACITOR_BANK,
                padre=board,
                lamina="L1",
                cifras=[PlanFigure(magnitud=Magnitude.KVAR, valor=capacity, donde="título")],
            )
        )
    sheet = PlanSheet(
        archivo="h1", codigo="L1", titulo=None, es_unifilar_general=True, otra_obra=False
    )
    return PlanReadout(laminas=[sheet], elementos=elements)


def _context(
    *,
    complete: tuple[bool, bool] = (True, True),
    capacities: tuple[float, float] = (100.0, 100.0),
    compensation: tuple[float, float] = (20.0, 30.0),
    fine_pen: float = 100.0,
) -> SedeContext:
    """Dos tableros generales con dos hijos cada uno. Hijos: 50 kW y 40 kVAr cada uno en
    horario de tienda; el banco compensa `compensation` kVAr."""
    store = (DAYS.hour >= 9) & (DAYS.hour < 21)
    rows = []
    meters = []
    for index, general in enumerate(("G1", "G2")):
        # Nombres que no contienen el del general, para que el plano no los una a él.
        kids = [f"Hijo {index}a", f"Hijo {index}b"]
        meters.append(
            MeterInfo(general, general, PowerUnit.KW, None, True, None, complete[index], 0.0)
        )
        meters += [
            MeterInfo(k, general, PowerUnit.KW, None, False, general, False, 0.0) for k in kids
        ]
        for ts, open_ in zip(DAYS, store, strict=True):
            kid_kw, kid_kvar = (50.0, 40.0) if open_ else (1.0, 0.0)
            rows += [(k, ts, kid_kw, kid_kvar, 15) for k in kids]
            general_kvar = 2 * kid_kvar - (compensation[index] if open_ else 0.0)
            rows.append((general, ts, 2 * kid_kw, general_kvar, 15))
    consumption = pd.DataFrame(rows, columns=["meter", "ts", "kw", "kvar", "muestras"])
    energy = pd.DataFrame(
        [("G1", "2030-01", 1.0, 500.0), ("G2", "2030-01", 1.0, 900.0)],
        columns=["meter", "mes", "kwh", "kvarh"],
    )
    charges = [
        ChargeData(
            concepto="Energía", categoria=ChargeCategory.ENERGY, monto=1000.0, moneda=Currency.PEN
        ),
    ]
    if fine_pen:
        charges.append(
            ChargeData(
                concepto="Reactiva",
                categoria=ChargeCategory.REACTIVE,
                monto=fine_pen,
                moneda=Currency.PEN,
            )
        )
    bill = BillData(mes="2030-01", cargos=charges, total_usd=0.0, total_pen=1298.0)
    plan = build_plan(_readout(capacities), [MeterRef(m.name) for m in meters])
    return SedeContext(meters, consumption, energy, [bill], exchange_rate=3.45, plan=plan)


def test_two_failing_banks_share_one_fine() -> None:
    found = {f.datos["banco"]: f for f in BancoCondensadores().run(_context())}
    assert set(found) == {"BC-G1", "BC-G2"}
    # La multa va al general con más reactiva (G2); el otro, sin monto.
    assert found["BC-G2"].soles_mes == pytest.approx(118.0)
    assert found["BC-G2"].accion.ahorro_soles_anio == pytest.approx(118.0 * 12)
    assert found["BC-G1"].soles_mes is None
    assert found["BC-G1"].accion.ahorro_soles_anio is None
    assert found["BC-G1"].accion.urgencia == Urgency.NOW
    assert found["BC-G1"].datos["porcentaje_capacidad"] == pytest.approx(20.0)
    assert found["BC-G1"].nota_certeza == "Rendimiento medido; la causa la confirma mantenimiento."


def test_incomplete_group_is_not_evaluated() -> None:
    [finding] = BancoCondensadores().run(_context(complete=(False, True)))
    assert finding.datos["banco"] == "BC-G2"
    assert finding.datos["no_evaluados"][0]["banco"] == "BC-G1"


def test_bank_that_performs_is_not_a_finding() -> None:
    # G1: 20 de 25 = 80 % ≥ 60 %.
    [finding] = BancoCondensadores().run(_context(capacities=(25.0, 100.0)))
    assert finding.datos["banco"] == "BC-G2"


def test_good_power_factor_is_not_a_finding() -> None:
    # G1 compensa los 80 kVAr que piden (factor de potencia 1), aunque sea 8 % de 1 000.
    context = _context(compensation=(80.0, 30.0), capacities=(1000.0, 100.0))
    [finding] = BancoCondensadores().run(context)
    assert finding.datos["banco"] == "BC-G2"


def test_no_fine_in_bills_is_not_a_finding() -> None:
    assert BancoCondensadores().run(_context(fine_pen=0.0)) == []
