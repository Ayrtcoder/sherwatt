"""Escribe huellas.json de una sede de demo desde sus archivos originales (B15, D§2).

Uso (desde backend/):
    python -m scripts.registrar_huellas --sede <carpeta>

Con huellas.json, volver a subir esos mismos archivos con POST /sedes reutiliza
lo ya procesado y no llama a la IA. Solo guarda huellas SHA-256 (sí va al repositorio).

- Consumo: el CSV o ZIP de DATA_DIR/crudo/ cuya huella coincide con ingesta.json
  (o --consumo).
- Plano: los PDF o imágenes de --plano (por defecto DATA_DIR/crudo/plano).
- Recibos: los PDF de --recibos (por defecto DATA_DIR/crudo/recibos); el mes de
  cada uno sale de DATA_DIR/crudo/lector_recibos/<carpeta>/llamadas.json, que
  escribe scripts/leer_recibos.
"""

import argparse
import json
import logging
import sys
from pathlib import Path

from app.config import Settings, get_settings
from app.services.billing.processed import load_bills
from app.services.fingerprints import (
    Fingerprints,
    consumption_fingerprint,
    files_fingerprints,
    save_fingerprints,
)
from app.services.ingestion.errors import IngestionError
from app.services.ingestion.processed import SUMMARY_FILE, file_sha256
from app.services.plan.processed import PLAN_FILE
from app.services.site_folder import site_folder

logger = logging.getLogger("registrar_huellas")

PLAN_EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg")


class FingerprintError(Exception):
    """No se pudieron registrar las huellas; el mensaje es para quien corre el script."""


def find_consumption(candidates: list[Path], expected: str) -> Path:
    """El archivo de consumo cuya huella coincide con la de ingesta.json."""
    for path in candidates:
        try:
            if consumption_fingerprint(path) == expected:
                return path
        except IngestionError:
            continue
    raise FingerprintError(
        "Ningún CSV o ZIP coincide con la huella de ingesta.json; indica el archivo con --consumo."
    )


def bill_months(calls_file: Path, paths: list[Path]) -> dict[str, str]:
    """{huella: mes} de cada recibo, según llamadas.json de leer_recibos."""
    if not calls_file.exists():
        raise FingerprintError(f"Falta {calls_file}: corre primero scripts.leer_recibos.")
    calls = json.loads(calls_file.read_text(encoding="utf-8"))
    month_of = {c["archivo"]: c["mes"] for c in calls if c.get("mes")}
    result: dict[str, str] = {}
    for path in paths:
        if path.name not in month_of:
            raise FingerprintError(f"{path.name} no aparece en {calls_file.name}.")
        result[file_sha256(path)] = month_of[path.name]
    return result


def build(
    processed: Path,
    consumption: Path,
    plan_paths: list[Path],
    bill_paths: list[Path],
    calls_file: Path,
) -> Fingerprints:
    """Arma las huellas y comprueba que correspondan a lo procesado."""
    expected = json.loads((processed / SUMMARY_FILE).read_text(encoding="utf-8"))["sha256"]
    if consumption_fingerprint(consumption) != expected:
        raise FingerprintError(f"{consumption.name} no es el CSV de ingesta.json.")
    if not (processed / PLAN_FILE).exists():
        raise FingerprintError("La sede no tiene plano.json.")
    if not plan_paths:
        raise FingerprintError("No hay archivos del plano.")
    recibos = bill_months(calls_file, bill_paths)
    known = {bill.mes for bill in load_bills(processed)}
    missing = sorted(set(recibos.values()) - known)
    if missing:
        raise FingerprintError(f"recibos.json no tiene estos meses: {', '.join(missing)}.")
    return Fingerprints(
        consumo=expected, plano=sorted(files_fingerprints(plan_paths)), recibos=recibos
    )


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description="Escribe huellas.json de una sede de demo.")
    parser.add_argument("--sede", required=True, help="carpeta en data/procesado/")
    parser.add_argument("--consumo", type=Path, help="CSV o ZIP de consumo")
    parser.add_argument("--plano", type=Path, help="carpeta del plano")
    parser.add_argument("--recibos", type=Path, help="carpeta de los recibos")
    args = parser.parse_args(argv)
    settings = settings or get_settings()
    raw = settings.data_dir / "crudo"
    try:
        processed = site_folder(settings.data_dir, args.sede)
        expected = json.loads((processed / SUMMARY_FILE).read_text(encoding="utf-8"))["sha256"]
        consumption = args.consumo or find_consumption(
            sorted([*raw.glob("*.csv"), *raw.glob("*.zip")]), expected
        )
        plan_dir = args.plano or raw / "plano"
        plan_paths = sorted(p for p in plan_dir.glob("*") if p.suffix.lower() in PLAN_EXTENSIONS)
        bill_paths = sorted((args.recibos or raw / "recibos").glob("*.pdf"))
        calls_file = raw / "lector_recibos" / args.sede / "llamadas.json"
        fingerprints = build(processed, consumption, plan_paths, bill_paths, calls_file)
    except (FingerprintError, IngestionError, OSError, ValueError, KeyError) as error:
        logger.error("Error: %s", error)
        return 1
    path = save_fingerprints(fingerprints, processed)
    logger.info(
        "Huellas guardadas en %s: consumo, %d archivo(s) del plano, %d recibo(s)",
        path,
        len(fingerprints.plano),
        len(fingerprints.recibos),
    )
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    sys.exit(main())
