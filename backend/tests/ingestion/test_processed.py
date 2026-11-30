"""Guardar y leer el consumo procesado, con el recorte (B4)."""

import json
from pathlib import Path

import numpy as np
import pytest

from app.services.ingestion import IngestionResult, ingest
from app.services.ingestion.processed import (
    CONSUMPTION_FILE,
    ENERGY_FILE,
    METERS_FILE,
    SUMMARY_FILE,
    file_sha256,
    load_processed,
    save_processed,
)
from scripts.procesar_consumo import main

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "consumo_recorte.csv.gz"


@pytest.fixture(scope="module")
def result() -> IngestionResult:
    return ingest(FIXTURE)


def test_round_trip_keeps_meters_and_values(result: IngestionResult, tmp_path: Path) -> None:
    save_processed(result, FIXTURE, tmp_path)
    loaded = load_processed(tmp_path)
    for saved, original in zip(loaded.meters, result.meters, strict=True):
        assert saved.name == original.name
        assert saved.board == original.board
        assert saved.unit == original.unit
        assert saved.duplicate_of == original.duplicate_of
        assert saved.is_general == original.is_general
        assert saved.parent == original.parent
        assert saved.group_complete == original.group_complete
    assert len(loaded.consumption) == len(result.consumption)
    assert np.allclose(loaded.consumption["kw"], result.consumption["kw"], atol=0.0005)
    assert (loaded.consumption["ts"] == result.consumption["ts"]).all()
    assert (
        loaded.monthly_energy["kvarh"].isna().sum() == result.monthly_energy["kvarh"].isna().sum()
    )


def test_summary_contents(result: IngestionResult, tmp_path: Path) -> None:
    save_processed(result, FIXTURE, tmp_path)
    summary = json.loads((tmp_path / SUMMARY_FILE).read_text(encoding="utf-8"))
    assert summary["archivo"] == FIXTURE.name
    assert summary["sha256"] == file_sha256(FIXTURE)
    assert summary["filas_leidas"] == result.rows_read
    assert summary["filas_repetidas_eliminadas"] == result.duplicate_rows_removed
    assert summary["pares_duplicados"][0]["duplicado"] == "Red normal"


def test_files_are_identical_when_regenerated(result: IngestionResult, tmp_path: Path) -> None:
    first, second = tmp_path / "a", tmp_path / "b"
    save_processed(result, FIXTURE, first)
    save_processed(result, FIXTURE, second)
    for name in (CONSUMPTION_FILE, METERS_FILE, ENERGY_FILE, SUMMARY_FILE):
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


def test_empty_cells_mean_null(result: IngestionResult, tmp_path: Path) -> None:
    save_processed(result, FIXTURE, tmp_path)
    line = next(
        row
        for row in (tmp_path / ENERGY_FILE).read_text(encoding="utf-8").splitlines()
        if row.startswith("Tablero TD-A3") and ",2026-05," in row
    )
    assert line.endswith(",")


def test_missing_files_are_reported(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError) as error:
        load_processed(tmp_path)
    assert CONSUMPTION_FILE in str(error.value)


def test_script_writes_the_four_files(tmp_path: Path) -> None:
    assert main([str(FIXTURE), str(tmp_path / "sede")]) == 0
    for name in (CONSUMPTION_FILE, METERS_FILE, ENERGY_FILE, SUMMARY_FILE):
        assert (tmp_path / "sede" / name).exists()


def test_script_reports_unreadable_file(tmp_path: Path) -> None:
    empty = tmp_path / "vacio.csv"
    empty.write_text("")
    assert main([str(empty), str(tmp_path / "sede")]) == 1
    assert not (tmp_path / "sede").exists()
