"""Arma un recorte del CSV de Zeia con algunos días, para las pruebas.

Uso (desde backend/):
    python -m scripts.crear_recorte <csv_crudo> <salida.csv.gz> --dias AAAA-MM-DD ...

Conserva las filas tal como vienen (incluidas las repetidas), solo con las
columnas que usa la ingesta más "Dispositivo" (para probar que se ignoran las
columnas que sobran).
"""

import argparse
import logging
from pathlib import Path

import pandas as pd

from app.services.ingestion.reader import CHUNK_SIZE, COLUMNS

logger = logging.getLogger(__name__)

EXTRA_COLUMN = "Dispositivo"


def build_fixture(source: Path, target: Path, days: list[str]) -> int:
    """Copia a `target` las filas de `source` cuya Fecha está en `days`."""
    columns = [*COLUMNS, EXTRA_COLUMN]
    wanted = set(days)
    parts = [
        chunk[chunk["Fecha"].isin(wanted)]
        for chunk in pd.read_csv(source, usecols=columns, dtype=str, chunksize=CHUNK_SIZE)
    ]
    header = pd.read_csv(source, nrows=0).columns
    fixture = pd.concat(parts)[[name for name in header if name in columns]]
    target.parent.mkdir(parents=True, exist_ok=True)
    fixture.to_csv(target, index=False, compression={"method": "gzip", "mtime": 0})
    logger.info("Recorte guardado en %s: %d filas", target, len(fixture))
    return len(fixture)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--dias", nargs="+", required=True)
    args = parser.parse_args()
    build_fixture(args.source, args.target, args.dias)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
