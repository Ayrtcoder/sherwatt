"""Huellas de los archivos de origen y caché entre sedes (B15, D§2 "Agregar sede").

Cada carpeta de DATA_DIR/procesado/ puede tener huellas.json con el SHA-256 de
los archivos de los que salió. Si se vuelve a subir un archivo con la misma
huella, se reutiliza lo ya procesado y no se llama a la IA.
"""

import hashlib
import json
import logging
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from pydantic import BaseModel, Field

from app.services.billing.models import BillData
from app.services.billing.processed import BILLS_FILE, load_bills
from app.services.ingestion.errors import IngestionError
from app.services.ingestion.processed import (
    CONSUMPTION_FILE,
    ENERGY_FILE,
    METERS_FILE,
    SUMMARY_FILE,
    file_sha256,
)
from app.services.ingestion.reader import MSG_BAD_ZIP, MSG_ZIP_WITHOUT_CSV
from app.services.plan.processed import PLAN_FILE
from app.services.site_folder import processed_root

logger = logging.getLogger(__name__)

FINGERPRINTS_FILE = "huellas.json"
UPLOADS_DIR = "subidas"
CONSUMPTION_FILES = (CONSUMPTION_FILE, METERS_FILE, ENERGY_FILE, SUMMARY_FILE)
BLOCK = 1 << 20


class Fingerprints(BaseModel):
    """Contenido de huellas.json."""

    consumo: str | None = None  # SHA-256 del CSV (el de adentro, si llegó en ZIP)
    plano: list[str] = Field(default_factory=list)  # huellas de sus archivos, ordenadas
    recibos: dict[str, str] = Field(default_factory=dict)  # huella → mes


def _sha256(handle: IO[bytes]) -> str:
    digest = hashlib.sha256()
    for block in iter(lambda: handle.read(BLOCK), b""):
        digest.update(block)
    return digest.hexdigest()


def consumption_fingerprint(path: Path) -> str:
    """Huella del CSV de consumo. Si es un ZIP, la del CSV de adentro (así un
    CSV y su ZIP tienen la misma huella); con varios CSV, la de sus huellas."""
    if not zipfile.is_zipfile(path):
        return file_sha256(path)
    try:
        with zipfile.ZipFile(path) as archive:
            members = sorted(
                name
                for name in archive.namelist()
                if name.lower().endswith(".csv") and not name.startswith("__MACOSX/")
            )
            if not members:
                raise IngestionError(MSG_ZIP_WITHOUT_CSV)
            hashes = []
            for name in members:
                with archive.open(name) as handle:
                    hashes.append(_sha256(handle))
    except (zipfile.BadZipFile, OSError) as error:
        raise IngestionError(MSG_BAD_ZIP) from error
    if len(hashes) == 1:
        return hashes[0]
    return hashlib.sha256("\n".join(hashes).encode("ascii")).hexdigest()


def files_fingerprints(paths: list[Path]) -> list[str]:
    return [file_sha256(path) for path in paths]


def load_fingerprints(folder: Path) -> Fingerprints | None:
    path = folder / FINGERPRINTS_FILE
    if not path.exists():
        return None
    return Fingerprints.model_validate_json(path.read_bytes())


def save_fingerprints(fingerprints: Fingerprints, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / FINGERPRINTS_FILE
    data = fingerprints.model_dump(mode="json")
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return path


@dataclass(frozen=True)
class CachedSite:
    """Una carpeta ya procesada con sus huellas."""

    folder: Path
    fingerprints: Fingerprints


def processed_folders(data_dir: Path, exclude: Path | None = None) -> list[Path]:
    """Carpetas de sedes procesadas: las de demo y las subidas, en orden estable."""
    root = processed_root(data_dir)
    folders: list[Path] = []
    for parent in (root, root / UPLOADS_DIR):
        if parent.is_dir():
            folders.extend(
                p for p in sorted(parent.iterdir()) if p.is_dir() and p.name != UPLOADS_DIR
            )
    skip = exclude.resolve() if exclude else None
    return [f for f in folders if f.resolve() != skip]


def cached_sites(data_dir: Path, exclude: Path | None = None) -> list[CachedSite]:
    """Carpetas con huellas.json válido (una dañada se ignora)."""
    sites: list[CachedSite] = []
    for folder in processed_folders(data_dir, exclude):
        try:
            fingerprints = load_fingerprints(folder)
        except ValueError:
            logger.warning("huellas.json inválido en %s; se ignora", folder.name)
            continue
        if fingerprints is not None:
            sites.append(CachedSite(folder, fingerprints))
    return sites


def find_consumption(sites: list[CachedSite], fingerprint: str) -> Path | None:
    """Carpeta con el consumo ya procesado de ese CSV."""
    for site in sites:
        if site.fingerprints.consumo == fingerprint and all(
            (site.folder / name).exists() for name in CONSUMPTION_FILES
        ):
            return site.folder
    return None


def find_plan(sites: list[CachedSite], fingerprints: list[str]) -> Path | None:
    """Carpeta con el plano ya leído de ese mismo conjunto de archivos."""
    wanted = sorted(fingerprints)
    for site in sites:
        if sorted(site.fingerprints.plano) == wanted and (site.folder / PLAN_FILE).exists():
            return site.folder
    return None


def find_bill(sites: list[CachedSite], fingerprint: str) -> BillData | None:
    """El recibo ya leído de ese PDF, si alguna carpeta lo tiene."""
    for site in sites:
        month = site.fingerprints.recibos.get(fingerprint)
        if month is None or not (site.folder / BILLS_FILE).exists():
            continue
        for bill in load_bills(site.folder):
            if bill.mes == month:
                return bill
    return None
