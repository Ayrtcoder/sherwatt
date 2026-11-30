"""Procesa el CSV de consumo de una sede y guarda el resultado en data/procesado/.

Uso (desde backend/):
    python -m scripts.procesar_consumo <csv_crudo> <carpeta_destino>

Ejemplo:
    python -m scripts.procesar_consumo "../data/crudo/<archivo>.csv" ../data/procesado/<sede>
"""

import argparse
import logging
from pathlib import Path

from app.services.ingestion import IngestionError, ingest
from app.services.ingestion.processed import save_processed

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Procesa el consumo de una sede.")
    parser.add_argument("source", type=Path, help="CSV o ZIP exportado por Zeia")
    parser.add_argument("target", type=Path, help="carpeta data/procesado/<sede>")
    args = parser.parse_args(argv)
    try:
        result = ingest(args.source)
    except IngestionError as error:
        logger.error(error.message)
        return 1
    save_processed(result, args.source, args.target)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    raise SystemExit(main())
