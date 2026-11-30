"""Pruebas de la lectura del consumo (D§4 paso 1, CA2.2)."""

import gzip
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from app.services.ingestion.errors import IngestionError
from app.services.ingestion.reader import read_consumption
from tests.ingestion.helpers import Row, frame, write_csv

ROWS = [
    Row(datetime(2026, 4, 1, 0, 0), "T1", "M1", 10.5, 2.0, 100.0, 50.0),
    Row(datetime(2026, 4, 1, 0, 1), "T1", "M1", 11.0, 2.5, 100.2, 50.1),
]


def test_reads_csv_with_internal_names(tmp_path: Path) -> None:
    data = read_consumption(write_csv(tmp_path / "c.csv", ROWS))
    assert list(data.columns) == ["ts", "board", "meter", "p", "q", "e_active", "e_reactive"]
    assert data["ts"].tolist() == [r.ts for r in ROWS]
    assert data["p"].tolist() == [10.5, 11.0]
    assert str(data["meter"].dtype) == "category"


def test_reads_gzip(tmp_path: Path) -> None:
    path = tmp_path / "c.csv.gz"
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        frame(ROWS).to_csv(handle, index=False)
    assert len(read_consumption(path)) == 2


def test_reads_zip(tmp_path: Path) -> None:
    path = tmp_path / "c.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("export/consumo.csv", frame(ROWS).to_csv(index=False))
    assert len(read_consumption(path)) == 2


def test_zip_without_csv_gives_simple_message(tmp_path: Path) -> None:
    path = tmp_path / "c.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("leeme.txt", "nada")
    with pytest.raises(IngestionError) as error:
        read_consumption(path)
    assert error.value.message == (
        "El archivo de consumo no contiene un CSV. Sube el archivo que exporta Zeia."
    )


def test_missing_columns_are_named(tmp_path: Path) -> None:
    path = tmp_path / "c.csv"
    frame(ROWS).drop(columns=["Potencia reactiva total"]).to_csv(path, index=False)
    with pytest.raises(IngestionError) as error:
        read_consumption(path)
    assert "Potencia reactiva total" in error.value.message


def test_empty_file_gives_simple_message(tmp_path: Path) -> None:
    path = tmp_path / "c.csv"
    path.write_text("")
    with pytest.raises(IngestionError) as error:
        read_consumption(path)
    assert "vacío" in error.value.message


def test_bad_dates_give_simple_message(tmp_path: Path) -> None:
    path = tmp_path / "c.csv"
    data = frame(ROWS)
    data["Fecha"] = "no es fecha"
    data.to_csv(path, index=False)
    with pytest.raises(IngestionError) as error:
        read_consumption(path)
    assert "fechas" in error.value.message
