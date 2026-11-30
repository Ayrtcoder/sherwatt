"""Ingesta del recorte real de Salaverry (5 días): valores de requirements.md.

Recorte: 18 y 19 de mayo, 21 y 22 de julio y 1 de agosto de 2026, con todas las
filas tal como vienen (también las repetidas). Lo arma scripts/crear_recorte.py.
Los valores del período completo (CA5.1: 795 filas repetidas, rango mensual del
alumbrado) se prueban en B4.
"""

from pathlib import Path

import numpy as np
import pytest

from app.models.enums import PowerUnit
from app.services.ingestion import IngestionResult, ingest

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "consumo_recorte.csv.gz"

KW_METERS = {
    "Tablero TD-A1 (Alumbrado Primer Piso)",
    "Tablero TD-A2 (Alumbrado Segundo Piso)",
    "Tablero TD-A3 (Alumbrado  Tercer Piso)",
    "Tablero TD-A4 (Alumbrado Cuarto Piso)",
    "Tablero TD-FE",
}
TG_TR2_CHILDREN = {
    "Chiller 1",
    "Chiller 2",
    "TF-BAHP",
    "TF-BAHS",
    "TF-UMAS 1",
    "TF-UMAS 2",
    "TF-VM",
    "SUBTD TG-TR2 (TF-AA1)",
}
LIGHTING = {m for m in KW_METERS if "Alumbrado" in m}


@pytest.fixture(scope="module")
def result() -> IngestionResult:
    return ingest(FIXTURE)


def test_fixture_has_18_meters(result: IngestionResult) -> None:
    assert len(result.meters) == 18


def test_units_detected_per_meter(result: IngestionResult) -> None:
    assert {m.name for m in result.meters if m.unit == PowerUnit.KW} == KW_METERS


def test_powers_are_in_kw_after_conversion(result: IngestionResult) -> None:
    # TG-TR2 viene en MW (≈ 0,13) y debe quedar en kW.
    assert 100 < result.meter("TG-TR2 (TF-AA)").mean_kw < 150


def test_duplicate_rows_are_removed(result: IngestionResult) -> None:
    assert result.duplicate_rows_removed > 0
    assert not result.consumption.duplicated(["meter", "ts"]).any()


def test_red_normal_is_same_circuit_as_tge_tr1(result: IngestionResult) -> None:
    """CA5.2."""
    [pair] = result.duplicate_pairs
    assert pair.duplicate == "Red normal"
    assert pair.original == "Llave General TGE-TR1"
    assert pair.correlation >= 0.99
    red_normal = result.meter("Red normal")
    assert red_normal.duplicate_of == "Llave General TGE-TR1"
    assert not red_normal.is_general
    assert red_normal.parent is None


def test_tg_tr2_is_complete_with_its_8_children(result: IngestionResult) -> None:
    """D§4 paso 5 y CA3.2."""
    general = result.meter("TG-TR2 (TF-AA)")
    assert general.is_general
    assert general.group_complete
    children = {m.name for m in result.meters if m.parent == "TG-TR2 (TF-AA)"}
    assert children == TG_TR2_CHILDREN


def test_lighting_boards_add_up_to_more_than_tg_tr1(result: IngestionResult) -> None:
    """D§4 paso 5: los 4 tableros de alumbrado suman más que TG-TR1 (2 % a 13 %)."""
    group = next(g for g in result.groups if g.general == "Llave general TG-TR1")
    assert set(group.children) == LIGHTING
    assert group.children_ratio is not None
    assert 1.02 <= group.children_ratio <= 1.13
    assert not group.complete


def test_red_de_emergencia_is_a_lone_general_near_zero(result: IngestionResult) -> None:
    meter = result.meter("Red de emergencia")
    assert meter.is_general
    assert not meter.group_complete
    assert abs(meter.mean_kw) < 1


def test_site_total_is_sum_of_non_duplicate_generals(result: IngestionResult) -> None:
    generals = {m.name for m in result.meters if m.is_general}
    assert generals == {
        "TG-TR2 (TF-AA)",
        "Llave general TG-TR1",
        "Llave General TGE-TR1",
        "Red de emergencia",
    }
    ts = result.site_total_kw.index[50]
    expected = result.consumption[
        (result.consumption["ts"] == ts) & result.consumption["meter"].isin(generals)
    ]["kw"].sum()
    assert result.site_total_kw[ts] == pytest.approx(expected)


def test_schedule_from_data(result: IngestionResult) -> None:
    """D§4: horario de tienda 9:00 a 21:00 y cerrado 23:00 a 8:00."""
    assert result.schedule.store_ranges == ((9, 21),)
    assert result.schedule.closed_ranges == ((23, 8),)


def test_monthly_energy_validation(result: IngestionResult) -> None:
    """D§4 paso 7: kvarh null solo en TD-A3 en mayo; la activa vale en todos."""
    energy = result.monthly_energy
    missing_kvarh = energy[energy["kvarh"].isna()][["meter", "mes"]].values.tolist()
    assert missing_kvarh == [["Tablero TD-A3 (Alumbrado  Tercer Piso)", "2026-05"]]
    assert not energy["kwh"].isna().any()


def test_reliable_counters_match_intervals_on_full_days(result: IngestionResult) -> None:
    """En mayo el recorte empieza el 18: el contador y la integral miden lo mismo."""
    may = result.monthly_energy[result.monthly_energy["mes"] == "2026-05"]
    may = may[may["kwh_intervalos"] > 100]
    ratio = may["kwh"] / may["kwh_intervalos"]
    assert np.all((ratio > 0.99) & (ratio < 1.06))
