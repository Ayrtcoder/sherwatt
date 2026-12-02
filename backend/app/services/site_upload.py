"""POST /sedes (B15, D§2 "Agregar sede", D§8): revisa los archivos, crea la sede y
guarda los originales. El procesamiento lo hace services/pipeline.py."""

import logging
import re
import secrets
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol

from sqlmodel import Session

from app.config import Settings
from app.models import Site, SiteStage, SiteStatus
from app.schemas.sedes import SedeCreada
from app.services.errors import ServiceError
from app.services.fingerprints import UPLOADS_DIR
from app.services.site_folder import raw_folder, site_folder

logger = logging.getLogger(__name__)

CONSUMPTION = "consumo"
PLAN = "plano"
BILLS = "recibos"
NAME_MAX = 120
FILE_NAME_MAX = 120
BLOCK = 1 << 20
HEAD = 1024  # bytes que se miran para reconocer el tipo de archivo

MSG_NO_NAME = "Escribe el nombre de la sede."
MSG_LONG_NAME = f"El nombre de la sede puede tener hasta {NAME_MAX} letras."
MSG_MISSING = "Falta el archivo de {field}."
MSG_ONE_CONSUMPTION = "Sube un solo archivo de consumo."
MSG_WRONG_CONSUMPTION = "{name}: el consumo debe ser el CSV que exporta Zeia o un ZIP con ese CSV."
MSG_WRONG_PLAN = "{name}: el plano debe venir en PDF o en imagen PNG o JPG."
MSG_WRONG_BILL = "{name}: cada recibo debe ser un PDF."

ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"


class UploadLike(Protocol):
    """Lo que se usa de un archivo subido (UploadFile de FastAPI lo cumple)."""

    filename: str | None
    file: BinaryIO


@dataclass(frozen=True)
class _Checked:
    upload: UploadLike
    name: str  # nombre original, solo la parte final


def _head(upload: UploadLike) -> bytes:
    upload.file.seek(0)
    head = upload.file.read(HEAD)
    upload.file.seek(0)
    return head


def _is_pdf(head: bytes) -> bool:
    return b"%PDF-" in head  # algunos PDF traen bytes antes del encabezado


def _consumption_ok(name: str, head: bytes) -> bool:
    lower = name.lower()
    if lower.endswith(".zip"):
        return head.startswith(ZIP_SIGNATURES)
    # Un CSV es texto: no puede ser un PDF ni un comprimido con otra extensión.
    return lower.endswith(".csv") and not head.startswith(ZIP_SIGNATURES) and not _is_pdf(head)


def _plan_ok(name: str, head: bytes) -> bool:
    lower = name.lower()
    if lower.endswith(".pdf"):
        return _is_pdf(head)
    if lower.endswith(".png"):
        return head.startswith(PNG_SIGNATURE)
    if lower.endswith((".jpg", ".jpeg")):
        return head.startswith(JPEG_SIGNATURE)
    return False


def _bill_ok(name: str, head: bytes) -> bool:
    return name.lower().endswith(".pdf") and _is_pdf(head)


def _present(uploads: list[UploadLike | None] | None) -> list[UploadLike]:
    """Los archivos que de verdad vinieron (un campo vacío llega sin nombre)."""
    return [u for u in uploads or [] if u is not None and u.filename]


def _check(
    uploads: list[UploadLike],
    field: str,
    accepts: Callable[[str, bytes], bool],
    message: str,
) -> list[_Checked]:
    if not uploads:
        raise ServiceError(MSG_MISSING.format(field=field))
    checked = []
    for upload in uploads:
        name = Path((upload.filename or "").replace("\\", "/")).name
        if not accepts(name, _head(upload)):
            raise ServiceError(message.format(name=name))
        checked.append(_Checked(upload, name))
    return checked


def safe_name(index: int, name: str) -> str:
    """Nombre en disco: número de orden + nombre original sin caracteres raros."""
    stem = re.sub(r"[^\w.\-() ]+", "_", name).strip(" .") or "archivo"
    return f"{index:02d}_{stem[-FILE_NAME_MAX:]}"


def original_name(path: Path) -> str:
    """El nombre que subió el gerente (sin el número de orden)."""
    prefix, _, rest = path.name.partition("_")
    return rest if prefix.isdigit() and rest else path.name


def _copy(items: list[_Checked], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for index, item in enumerate(items, start=1):
        item.upload.file.seek(0)
        with (folder / safe_name(index, item.name)).open("wb") as target:
            shutil.copyfileobj(item.upload.file, target, BLOCK)


def create_site(
    session: Session,
    settings: Settings,
    nombre: str | None,
    consumo: list[UploadLike | None] | None,
    plano: list[UploadLike | None] | None,
    recibos: list[UploadLike | None] | None,
) -> SedeCreada:
    """Revisa todo, crea la sede en "procesando" y guarda los originales.

    Lanza ServiceError (400) con un mensaje simple si algo falta o no es del tipo
    pedido; en ese caso no se crea nada.
    """
    name = (nombre or "").strip()
    if not name:
        raise ServiceError(MSG_NO_NAME)
    if len(name) > NAME_MAX:
        raise ServiceError(MSG_LONG_NAME)
    consumption = _present(consumo)
    if len(consumption) > 1:
        raise ServiceError(MSG_ONE_CONSUMPTION)
    groups = {
        CONSUMPTION: _check(consumption, CONSUMPTION, _consumption_ok, MSG_WRONG_CONSUMPTION),
        PLAN: _check(_present(plano), PLAN, _plan_ok, MSG_WRONG_PLAN),
        BILLS: _check(_present(recibos), BILLS, _bill_ok, MSG_WRONG_BILL),
    }

    site = Site(nombre=name, estado=SiteStatus.PROCESSING, etapa=SiteStage.CONSUMPTION)
    session.add(site)
    session.flush()
    # La carpeta la genera el backend: id + 8 letras al azar (D§3).
    carpeta = f"{UPLOADS_DIR}/{site.id}-{secrets.token_hex(4)}"
    site_folder(settings.data_dir, carpeta)  # comprueba que quede dentro de procesado/
    raw = raw_folder(settings.data_dir, carpeta)
    site.carpeta = carpeta
    try:
        for field, items in groups.items():
            _copy(items, raw / field)
        session.add(site)
        session.commit()
    except BaseException:
        session.rollback()
        shutil.rmtree(raw, ignore_errors=True)
        raise
    session.refresh(site)
    logger.info(
        "Sede %d creada (%s): %d plano, %d recibos",
        site.id,
        carpeta,
        len(groups[PLAN]),
        len(groups[BILLS]),
    )
    return SedeCreada(id=site.id or 0, estado=site.estado, etapa=site.etapa)
