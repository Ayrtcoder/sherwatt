"""Lectura del consumo exportado por Zeia (CSV, CSV comprimido o ZIP), D§4 paso 1."""

import logging
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO

import pandas as pd

from app.services.ingestion.errors import IngestionError

logger = logging.getLogger(__name__)

# Columnas del CSV de Zeia que usamos → nombres internos.
COLUMNS: dict[str, str] = {
    "Fecha": "date",
    "Hora": "time",
    "Tablero": "board",
    "Punto de Medicion": "meter",
    "Potencia activa total": "p",
    "Potencia reactiva total": "q",
    "Consumo de energía activa hacia adelante": "e_active",
    "Consumo de energía reactiva hacia adelante": "e_reactive",
}
NUMERIC = ["p", "q", "e_active", "e_reactive"]
CHUNK_SIZE = 500_000

MSG_ZIP_WITHOUT_CSV = "El archivo de consumo no contiene un CSV. Sube el archivo que exporta Zeia."
MSG_BAD_ZIP = "No pudimos abrir el archivo comprimido de consumo. Revisa que no esté dañado."
MSG_EMPTY = "El archivo de consumo está vacío. Sube el archivo que exporta Zeia."
MSG_NOT_CSV = (
    "No pudimos leer el archivo de consumo. Sube el CSV (o ZIP con el CSV) que exporta Zeia."
)
MSG_BAD_DATES = (
    "No pudimos leer las fechas y horas del archivo de consumo. "
    "Sube el archivo que exporta Zeia sin modificarlo."
)

Opener = Callable[[], IO[bytes]]


def _missing_columns_message(missing: list[str]) -> str:
    return (
        "Al archivo de consumo le faltan estas columnas: "
        + ", ".join(missing)
        + ". Sube el archivo que exporta Zeia sin modificarlo."
    )


def _read_chunks(open_source: Opener, compression: str | None) -> Iterator[pd.DataFrame]:
    """Revisa el encabezado y lee por partes solo las columnas que usamos."""
    try:
        with open_source() as handle:
            header = pd.read_csv(handle, nrows=0, compression=compression)
    except pd.errors.EmptyDataError as exc:
        raise IngestionError(MSG_EMPTY) from exc
    except (UnicodeDecodeError, pd.errors.ParserError, OSError) as exc:
        raise IngestionError(MSG_NOT_CSV) from exc
    missing = [name for name in COLUMNS if name not in header.columns]
    if missing:
        raise IngestionError(_missing_columns_message(missing))
    with open_source() as handle:
        reader = pd.read_csv(
            handle,
            usecols=list(COLUMNS),
            dtype={
                "Fecha": str,
                "Hora": str,
                "Tablero": "category",
                "Punto de Medicion": "category",
            },
            chunksize=CHUNK_SIZE,
            compression=compression,
        )
        for chunk in reader:
            yield chunk.rename(columns=COLUMNS)


def _iter_chunks(path: Path) -> Iterator[pd.DataFrame]:
    if not zipfile.is_zipfile(path):
        compression = "gzip" if path.suffix.lower() == ".gz" else None
        yield from _read_chunks(lambda: path.open("rb"), compression)
        return
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise IngestionError(MSG_BAD_ZIP) from exc
    with archive:
        members = sorted(
            name
            for name in archive.namelist()
            if name.lower().endswith(".csv") and not name.startswith("__MACOSX/")
        )
        if not members:
            raise IngestionError(MSG_ZIP_WITHOUT_CSV)
        for name in members:
            logger.info("Leyendo %s dentro del ZIP", name)
            yield from _read_chunks(lambda name=name: archive.open(name), None)


def _parse_timestamps(frame: pd.DataFrame) -> pd.Series:
    text = frame["date"].str.strip() + " " + frame["time"].str.strip()
    try:
        return pd.to_datetime(text, format="%Y-%m-%d %H:%M")
    except (ValueError, TypeError):
        try:
            return pd.to_datetime(text, format="mixed", dayfirst=True)
        except (ValueError, TypeError) as exc:
            raise IngestionError(MSG_BAD_DATES) from exc


def read_consumption(path: str | Path) -> pd.DataFrame:
    """Lee el archivo de consumo y devuelve una fila por medidor y minuto.

    Columnas: ts, board, meter, p, q, e_active, e_reactive, en las unidades
    originales del archivo y en el mismo orden del archivo.
    """
    path = Path(path)
    parts: list[pd.DataFrame] = []
    for chunk in _iter_chunks(path):
        chunk["ts"] = _parse_timestamps(chunk)
        for column in NUMERIC:
            chunk[column] = pd.to_numeric(chunk[column], errors="coerce")
        parts.append(chunk[["ts", "board", "meter", *NUMERIC]])
    if not parts:
        raise IngestionError(MSG_EMPTY)
    frame = pd.concat(parts, ignore_index=True)
    if frame.empty:
        raise IngestionError(MSG_EMPTY)
    for column in ("board", "meter"):
        frame[column] = frame[column].astype(str).str.strip().astype("category")
    logger.info("Consumo leído: %d filas, %d medidores", len(frame), frame["meter"].nunique())
    return frame
