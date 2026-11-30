"""Consumo procesado de Salaverry (B4): valores del CSV completo sin el CSV crudo.

Las pruebas leen solo data/procesado/salaverry/, que va al repositorio, y
recalculan con la lógica de B3 lo que se puede recalcular desde los intervalos
de 15 minutos. La última prueba compara con el CSV crudo y se salta si no está.
"""

import filecmp
import json
from pathlib import Path

import pytest

from app.config import BACKEND_DIR
from app.services.ingestion import ingest
from app.services.ingestion.ingest import site_total
from app.services.ingestion.meters import build_hierarchy, find_duplicate_meters
from app.services.ingestion.processed import (
    CONSUMPTION_FILE,
    ENERGY_FILE,
    METERS_FILE,
    SUMMARY_FILE,
    ProcessedConsumption,
    file_sha256,
    load_processed,
    save_processed,
)
from app.services.ingestion.schedule import compute_schedule

PROCESSED_DIR = BACKEND_DIR.parent / "data" / "procesado" / "salaverry"
RAW_DIR = BACKEND_DIR.parent / "data" / "crudo"

TG_TR1 = "Llave general TG-TR1"
TG_TR2 = "TG-TR2 (TF-AA)"
TD_A3 = "Tablero TD-A3 (Alumbrado  Tercer Piso)"


@pytest.fixture(scope="module")
def data() -> ProcessedConsumption:
    return load_processed(PROCESSED_DIR)


@pytest.fixture(scope="module")
def groups(data: ProcessedConsumption) -> dict:
    duplicates = {m.name for m in data.meters if m.duplicate_of}
    return {g.general: g for g in build_hierarchy(data.consumption, data.boards(), duplicates)}


# --- ingesta.json ---------------------------------------------------------------


def test_summary_records_795_duplicate_rows(data: ProcessedConsumption) -> None:
    """CA5.1."""
    assert data.summary["filas_leidas"] == 4_508_280
    assert data.summary["filas_repetidas_eliminadas"] == 795


def test_summary_records_the_duplicate_meter_pair(data: ProcessedConsumption) -> None:
    [pair] = data.summary["pares_duplicados"]
    assert (pair["duplicado"], pair["original"]) == ("Red normal", "Llave General TGE-TR1")
    assert pair["correlacion"] >= 0.99
    assert pair["diferencia_media"] < 0.10


# --- consumo_15min.csv.gz -----------------------------------------------------------


def test_consumption_covers_april_to_september(data: ProcessedConsumption) -> None:
    ts = data.consumption["ts"]
    assert str(ts.min()) == "2026-04-01 00:00:00"
    assert str(ts.max()) == "2026-09-30 23:45:00"
    assert data.consumption["meter"].nunique() == 18


def test_consumption_has_one_row_per_meter_and_interval(data: ProcessedConsumption) -> None:
    assert not data.consumption.duplicated(["meter", "ts"]).any()
    assert data.consumption["muestras"].between(1, 15).all()
    assert (data.consumption["ts"].dt.minute % 15 == 0).all()


def test_duplicate_meter_is_recomputed_from_intervals(data: ProcessedConsumption) -> None:
    """CA5.2, recalculado con la lógica de B3."""
    [pair] = find_duplicate_meters(data.consumption, data.boards())
    assert (pair.duplicate, pair.original) == ("Red normal", "Llave General TGE-TR1")
    assert pair.correlation >= 0.99
    assert data.meter("Red normal").duplicate_of == "Llave General TGE-TR1"


# --- jerarquía (medidores.json) -------------------------------------------------------


def test_lighting_adds_8_3_percent_more_than_tg_tr1(groups: dict) -> None:
    group = groups[TG_TR1]
    assert len(group.children) == 4
    assert group.children_ratio == pytest.approx(1.083, abs=0.001)
    assert not group.complete


def test_lighting_excess_per_month_is_between_2_and_13_percent(
    data: ProcessedConsumption,
) -> None:
    """D§4 paso 5: entre 2 % y 13 % según el mes."""
    consumption = data.consumption
    children = [m.name for m in data.meters if m.parent == TG_TR1]
    for month, part in consumption.groupby(consumption["ts"].dt.strftime("%Y-%m")):
        wide = part.pivot(index="ts", columns="meter", values="kw")[[TG_TR1, *children]].dropna()
        ratio = wide[children].sum(axis=1).mean() / wide[TG_TR1].mean()
        assert 1.02 <= ratio <= 1.13, month


def test_tg_tr2_is_complete_with_8_children(data: ProcessedConsumption, groups: dict) -> None:
    assert groups[TG_TR2].complete
    assert len(groups[TG_TR2].children) == 8
    assert data.meter(TG_TR2).group_complete


def test_saved_hierarchy_matches_recomputed(data: ProcessedConsumption, groups: dict) -> None:
    for meter in data.meters:
        assert meter.is_general == (meter.name in groups), meter.name
        if meter.is_general:
            assert meter.group_complete == groups[meter.name].complete, meter.name
        else:
            parent = next((g for g, info in groups.items() if meter.name in info.children), None)
            assert meter.parent == parent, meter.name


# --- horarios -------------------------------------------------------------------------


def test_schedule_from_six_months(data: ProcessedConsumption) -> None:
    generals = sorted(m.name for m in data.meters if m.is_general)
    schedule = compute_schedule(site_total(data.consumption, generals))
    assert schedule.store_ranges == ((9, 21),)
    assert schedule.closed_ranges == ((23, 8),)


# --- energia_mensual.csv --------------------------------------------------------------


def test_monthly_energy_has_every_meter_and_month(data: ProcessedConsumption) -> None:
    energy = data.monthly_energy
    assert len(energy) == 18 * 6
    assert sorted(energy["mes"].unique()) == [f"2026-{m:02d}" for m in range(4, 10)]


def test_kvarh_null_only_in_td_a3_april_to_june(data: ProcessedConsumption) -> None:
    """D§4 paso 7."""
    energy = data.monthly_energy
    missing = energy[energy["kvarh"].isna()][["meter", "mes"]].values.tolist()
    assert missing == [[TD_A3, "2026-04"], [TD_A3, "2026-05"], [TD_A3, "2026-06"]]
    assert not energy["kwh"].isna().any()


# --- comparación con el CSV crudo (solo si existe) -----------------------------------


def _raw_csv() -> Path | None:
    summary_path = PROCESSED_DIR / SUMMARY_FILE
    if not summary_path.exists():
        return None
    name = json.loads(summary_path.read_text(encoding="utf-8"))["archivo"]
    path = RAW_DIR / name
    return path if path.exists() else None


RAW_CSV = _raw_csv()


@pytest.mark.skipif(RAW_CSV is None, reason="El CSV crudo no está en data/crudo/.")
def test_processed_files_match_raw_csv(data: ProcessedConsumption, tmp_path: Path) -> None:
    """Volver a procesar el CSV crudo da exactamente los mismos archivos."""
    assert RAW_CSV is not None
    assert file_sha256(RAW_CSV) == data.summary["sha256"]
    save_processed(ingest(RAW_CSV), RAW_CSV, tmp_path)
    for name in (CONSUMPTION_FILE, METERS_FILE, ENERGY_FILE, SUMMARY_FILE):
        assert filecmp.cmp(tmp_path / name, PROCESSED_DIR / name, shallow=False), name
