"""Consumo ya procesado en data/procesado/<sede>/ (D§2, "Consumo procesado").

Lo escribe scripts/procesar_consumo.py y lo lee cargar_demo, sin necesitar el
CSV crudo (NF8).
"""

import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from app.models.enums import PowerUnit
from app.services.ingestion.ingest import IngestionResult, MeterInfo

logger = logging.getLogger(__name__)

CONSUMPTION_FILE = "consumo_15min.csv.gz"
METERS_FILE = "medidores.json"
ENERGY_FILE = "energia_mensual.csv"
SUMMARY_FILE = "ingesta.json"

TS_FORMAT = "%Y-%m-%d %H:%M"
FLOAT_FORMAT = "%.3f"
DECIMALS = 6  # para correlación y diferencia media en ingesta.json


@dataclass(frozen=True)
class ProcessedConsumption:
    """Lo que se lee de data/procesado/<sede>/."""

    meters: list[MeterInfo]
    consumption: pd.DataFrame  # meter, ts, kw, kvar, muestras
    monthly_energy: pd.DataFrame  # meter, mes, kwh, kvarh
    summary: dict[str, Any]

    def meter(self, name: str) -> MeterInfo:
        """Busca un medidor por nombre."""
        return next(m for m in self.meters if m.name == name)

    def boards(self) -> dict[str, str]:
        """Tablero de cada medidor."""
        return {m.name: m.board for m in self.meters}


def file_sha256(path: Path) -> str:
    """Huella SHA-256 de un archivo, leído por partes."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path: Path, data: Any) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def save_processed(result: IngestionResult, source: Path, target_dir: Path) -> None:
    """Guarda los 4 archivos del consumo procesado.

    Los archivos salen iguales byte a byte si se vuelven a generar con el mismo
    CSV (gzip sin fecha, saltos de línea "\\n"), así Git no ve cambios falsos.
    """
    target_dir.mkdir(parents=True, exist_ok=True)

    consumption = result.consumption.rename(columns={"meter": "medidor"})[
        ["medidor", "ts", "kw", "kvar", "muestras"]
    ]
    consumption.to_csv(
        target_dir / CONSUMPTION_FILE,
        index=False,
        date_format=TS_FORMAT,
        float_format=FLOAT_FORMAT,
        lineterminator="\n",
        compression={"method": "gzip", "mtime": 0},
    )

    energy = result.monthly_energy.rename(columns={"meter": "medidor"})[
        ["medidor", "mes", "kwh", "kvarh"]
    ]
    energy.to_csv(
        target_dir / ENERGY_FILE, index=False, float_format=FLOAT_FORMAT, lineterminator="\n"
    )

    meters = [
        {
            "nombre": m.name,
            "tablero": m.board,
            "unidad_original": m.unit.value,
            "duplicado_de": m.duplicate_of,
            "es_general": m.is_general,
            "padre": m.parent,
            "grupo_completo": m.group_complete,
        }
        for m in result.meters
    ]
    _write_json(target_dir / METERS_FILE, meters)

    summary = {
        "archivo": source.name,
        "sha256": file_sha256(source),
        "filas_leidas": result.rows_read,
        "filas_repetidas_eliminadas": result.duplicate_rows_removed,
        "pares_duplicados": [
            {
                "duplicado": pair.duplicate,
                "original": pair.original,
                "correlacion": round(pair.correlation, DECIMALS),
                "diferencia_media": round(pair.mean_diff, DECIMALS),
            }
            for pair in result.duplicate_pairs
        ],
    }
    _write_json(target_dir / SUMMARY_FILE, summary)
    logger.info("Consumo procesado guardado en %s", target_dir)


def load_processed(source_dir: Path) -> ProcessedConsumption:
    """Lee el consumo procesado de una sede."""
    missing = [
        name
        for name in (CONSUMPTION_FILE, METERS_FILE, ENERGY_FILE, SUMMARY_FILE)
        if not (source_dir / name).exists()
    ]
    if missing:
        raise FileNotFoundError(
            f"Faltan archivos del consumo procesado en {source_dir}: {', '.join(missing)}"
        )

    consumption = pd.read_csv(
        source_dir / CONSUMPTION_FILE,
        dtype={"medidor": str, "kw": float, "kvar": float, "muestras": int},
    )
    consumption["ts"] = pd.to_datetime(consumption["ts"], format=TS_FORMAT)
    consumption = consumption.rename(columns={"medidor": "meter"})

    energy = pd.read_csv(
        source_dir / ENERGY_FILE,
        dtype={"medidor": str, "mes": str, "kwh": float, "kvarh": float},
    ).rename(columns={"medidor": "meter"})

    means = consumption.groupby("meter")["kw"].mean()
    raw_meters = json.loads((source_dir / METERS_FILE).read_text(encoding="utf-8"))
    meters = [
        MeterInfo(
            name=m["nombre"],
            board=m["tablero"],
            unit=PowerUnit(m["unidad_original"]),
            duplicate_of=m["duplicado_de"],
            is_general=m["es_general"],
            parent=m["padre"],
            group_complete=m["grupo_completo"],
            mean_kw=float(means.get(m["nombre"], float("nan"))),
        )
        for m in raw_meters
    ]
    summary = json.loads((source_dir / SUMMARY_FILE).read_text(encoding="utf-8"))
    return ProcessedConsumption(meters, consumption, energy, summary)
