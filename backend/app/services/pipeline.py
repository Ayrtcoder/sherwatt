"""Procesamiento de una sede subida con POST /sedes (B15, D§2).

Etapas: consumo → plano → recibos → análisis → textos → lista. Cada etapa escribe
sus archivos en DATA_DIR/procesado/<carpeta>/ con el mismo formato que la demo
y, al final, todo se carga a la base en una sola transacción con el mismo código
que cargar_demo. Si un archivo ya se procesó antes (misma huella), se reutiliza
y no se llama a la IA (services/fingerprints.py).
"""

import json
import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.engine import Engine
from sqlmodel import Session

from app.config import Settings
from app.models import Site, SiteStage, SiteStatus
from app.services.agents.advisor import advise_site
from app.services.agents.bill_reader import MSG_REPEATED_MONTH, BillReaderError, read_bill
from app.services.agents.clarity_reviewer import TextError
from app.services.agents.llm import DEFAULT_MODELS, LLMClient, LLMError, get_llm_client
from app.services.agents.plan_reader import (
    MAX_OUTPUT_TOKENS,
    TIMEOUT_S,
    PlanReaderError,
    read_plan_sheets,
    render_files,
)
from app.services.areas import AREAS_FILE
from app.services.billing.models import BillData
from app.services.billing.processed import save_bills
from app.services.demo_loader import (
    TEXTS_FILE,
    PreparedSite,
    analyze_site,
    approved_texts,
    save_site,
)
from app.services.fingerprints import (
    CONSUMPTION_FILES,
    CachedSite,
    Fingerprints,
    cached_sites,
    consumption_fingerprint,
    files_fingerprints,
    find_bill,
    find_consumption,
    find_plan,
    processed_folders,
    save_fingerprints,
)
from app.services.ingestion.errors import IngestionError
from app.services.ingestion.ingest import ingest
from app.services.ingestion.processed import METERS_FILE, file_sha256, save_processed
from app.services.plan.linking import MeterRef
from app.services.plan.processed import (
    PLAN_FILE,
    build_plan,
    load_plan,
    plan_areas,
    save_areas,
    save_plan,
)
from app.services.plan.rules import PlanReadoutError
from app.services.site_folder import raw_folder, site_folder
from app.services.site_upload import BILLS, CONSUMPTION, PLAN, original_name

logger = logging.getLogger(__name__)

LABELS = {
    SiteStage.CONSUMPTION: "Consumo",
    SiteStage.PLAN: "Plano",
    SiteStage.BILLS: "Recibos",
    SiteStage.ANALYSIS: "Análisis",
    SiteStage.TEXTS: "Textos",
    SiteStage.DONE: "Carga final",
}
MSG_UNEXPECTED = "Ocurrió un error inesperado en la etapa {etapa}. Intenta de nuevo."
MSG_INTERRUPTED = "El procesamiento se interrumpió. Vuelve a subir los archivos."
MSG_NO_FILES = "No encontramos los archivos subidos. Vuelve a subirlos."
MSG_BAD_PLAN = "La lectura del plano no es coherente ({detail}). Revisa el plano."


class StageError(Exception):
    """Error de una etapa con un mensaje simple, listo para mostrar."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Clients:
    """Cómo obtener el cliente de IA de cada etapa. Solo se crea si hace falta
    (con caché no se crea ninguno). Las pruebas pasan clientes con respuestas grabadas."""

    plan: Callable[[], LLMClient]
    bills: Callable[[], LLMClient]
    texts: Callable[[], LLMClient]


def default_clients(settings: Settings) -> Clients:
    """Plano y textos: su proveedor propio (vacío = el modelo predeterminado del
    proveedor, claude-sonnet-5-5 con claude); recibos: LLM_PROVIDER y LLM_MODEL,
    como scripts/leer_recibos (D§2, D§11)."""

    def plan() -> LLMClient:
        provider = settings.plano_llm_provider
        return get_llm_client(
            settings,
            provider=provider,
            model=settings.plano_llm_model or DEFAULT_MODELS[provider],
            timeout_s=TIMEOUT_S,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )

    def texts() -> LLMClient:
        provider = settings.textos_llm_provider
        return get_llm_client(
            settings,
            provider=provider,
            model=settings.textos_llm_model or DEFAULT_MODELS[provider],
        )

    return Clients(plan=plan, bills=lambda: get_llm_client(settings), texts=texts)


@dataclass(frozen=True)
class UploadedFiles:
    consumption: Path
    plan: list[Path]
    bills: list[Path]


def uploaded_files(raw: Path) -> UploadedFiles:
    """Los originales guardados por POST /sedes, en el orden en que se subieron."""

    def listing(field: str) -> list[Path]:
        folder = raw / field
        return sorted(p for p in folder.iterdir() if p.is_file()) if folder.is_dir() else []

    consumption, plan, bills = listing(CONSUMPTION), listing(PLAN), listing(BILLS)
    if len(consumption) != 1 or not plan or not bills:
        raise StageError(MSG_NO_FILES)
    return UploadedFiles(consumption[0], plan, bills)


# --- Base de datos -----------------------------------------------------------------------


def _set_stage(engine: Engine, site_id: int, stage: SiteStage) -> None:
    with Session(engine) as session:
        site = session.get(Site, site_id)
        if site is not None:
            site.etapa = stage
            session.add(site)
            session.commit()


def _fail(engine: Engine, site_id: int, message: str) -> None:
    with Session(engine) as session:
        site = session.get(Site, site_id)
        if site is not None:
            site.estado = SiteStatus.ERROR
            site.error = message
            session.add(site)
            session.commit()


def mark_interrupted(engine: Engine) -> int:
    """Al arrancar la API: las sedes que quedaron en "procesando" pasan a "error"
    (no se reanudan). Devuelve cuántas."""
    with Session(engine) as session:
        result = session.execute(
            update(Site)
            .where(Site.estado == SiteStatus.PROCESSING)  # type: ignore[arg-type]
            .values(estado=SiteStatus.ERROR, error=MSG_INTERRUPTED)
        )
        session.commit()
    count = result.rowcount or 0  # type: ignore[attr-defined]
    if count:
        logger.warning("%d sede(s) quedaron a medias por un reinicio: pasan a error", count)
    return count


# --- Etapas ------------------------------------------------------------------------------


def _copy_files(source: Path, target: Path, names: tuple[str, ...]) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        if (source / name).exists():
            shutil.copyfile(source / name, target / name)


def consumption_stage(
    path: Path, target: Path, sites: list[CachedSite], fingerprints: Fingerprints
) -> Path | None:
    """Consumo procesado en `target`. Devuelve la carpeta de caché usada, o None."""
    fingerprints.consumo = consumption_fingerprint(path)
    cached = find_consumption(sites, fingerprints.consumo)
    if cached is not None:
        _copy_files(cached, target, CONSUMPTION_FILES)
        logger.info("Consumo: reutilizado de %s (sin procesar el CSV)", cached.name)
        return cached
    save_processed(ingest(path), path, target)
    return None


def _meters(target: Path) -> tuple[list[MeterRef], set[str]]:
    raw = json.loads((target / METERS_FILE).read_text(encoding="utf-8"))
    refs = [MeterRef(name=m["nombre"], duplicate_of=m["duplicado_de"]) for m in raw]
    generals = {m["nombre"] for m in raw if m["es_general"] and not m["duplicado_de"]}
    return refs, generals


def plan_stage(
    paths: list[Path],
    target: Path,
    sites: list[CachedSite],
    fingerprints: Fingerprints,
    consumption_source: Path | None,
    client: Callable[[], LLMClient],
) -> None:
    """plano.json y areas.json en `target`."""
    fingerprints.plano = sorted(files_fingerprints(paths))
    refs, generals = _meters(target)
    cached = find_plan(sites, fingerprints.plano)
    if cached is not None and cached == consumption_source:
        # Mismo plano y mismos medidores: se copian también los nombres de áreas.
        _copy_files(cached, target, (PLAN_FILE, AREAS_FILE))
        logger.info("Plano: reutilizado de %s (sin IA)", cached.name)
        return
    if cached is not None:
        previous = load_plan(cached)
        if previous is not None:
            plan = build_plan(previous.lectura, refs)
            save_plan(plan, target)
            save_areas(plan_areas(plan, generals), target)
            logger.info("Plano: lectura reutilizada de %s (sin IA)", cached.name)
            return
    sheets = render_files([(original_name(p), p.read_bytes()) for p in paths])
    reading = read_plan_sheets(sheets, client())
    logger.info(
        "Plano leído con %s: %d intento(s), costo USD %s",
        reading.model,
        len(reading.attempts),
        reading.usage.cost_usd,
    )
    plan = build_plan(reading.readout, refs)
    save_plan(plan, target)
    save_areas(plan_areas(plan, generals), target)


def bills_stage(
    paths: list[Path],
    target: Path,
    sites: list[CachedSite],
    fingerprints: Fingerprints,
    client: Callable[[], LLMClient],
) -> None:
    """recibos.json en `target`. Solo los recibos nuevos van a la IA."""
    bills: list[BillData] = []
    seen: dict[str, str] = {}
    reader: LLMClient | None = None
    for path in paths:
        name = original_name(path)
        fingerprint = file_sha256(path)
        bill = find_bill(sites, fingerprint)
        if bill is not None:
            logger.info("Recibo %s: reutilizado (%s, sin IA)", name, bill.mes)
        else:
            reader = reader or client()
            reading = read_bill(path.read_bytes(), reader, source=name)
            logger.info(
                "Recibo %s leído (%s): costo USD %s", name, reading.bill.mes, reading.usage.cost_usd
            )
            bill = reading.bill
        if bill.mes in seen:
            raise BillReaderError(
                MSG_REPEATED_MONTH.format(first=seen[bill.mes], second=name, month=bill.mes)
            )
        seen[bill.mes] = name
        fingerprints.recibos[fingerprint] = bill.mes
        bills.append(bill)
    save_bills(bills, target)


def _write_candidate(path: Path, content: str) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(content, encoding="utf-8")
    temp.replace(path)


def texts_stage(
    prepared: PreparedSite, target: Path, data_dir: Path, client: Callable[[], LLMClient]
) -> list[dict[str, str | None]] | None:
    """Textos aprobados para los hallazgos, o None (la sede queda con los textos
    base del detector). Primero busca un textos.json que sirva tal cual."""
    for folder in processed_folders(data_dir, exclude=target):
        path = folder / TEXTS_FILE
        if not path.exists():
            continue
        try:
            texts = approved_texts(path, prepared)
        except TextError:
            continue
        shutil.copyfile(path, target / TEXTS_FILE)
        logger.info("Textos: reutilizados de %s (sin IA)", folder.name)
        return texts
    try:
        writer = client()
        candidate = advise_site(prepared.findings, writer, prepared.names)
    except (LLMError, TextError) as error:
        logger.warning("Textos: no se pudieron redactar (%s); quedan los textos base", error)
        return None
    cost = getattr(writer, "total_cost_usd", None)
    logger.info("Textos redactados: costo USD %s", cost() if callable(cost) else "desconocido")
    if not candidate.aprobado:
        logger.warning("Textos: el revisor no los aprobó; quedan los textos base")
        return None
    _write_candidate(target / TEXTS_FILE, candidate.model_dump_json(indent=2))
    try:
        return approved_texts(target / TEXTS_FILE, prepared)
    except TextError as error:
        logger.warning("Textos: %s; quedan los textos base", error)
        return None


# --- Orquestación ------------------------------------------------------------------------


def _message(error: Exception) -> str | None:
    """Mensaje simple de un error conocido; None si es inesperado."""
    if isinstance(error, (StageError, IngestionError, PlanReaderError, BillReaderError, LLMError)):
        return error.message
    if isinstance(error, PlanReadoutError):
        return MSG_BAD_PLAN.format(detail=error)
    return None


def run_pipeline(
    engine: Engine, settings: Settings, site_id: int, clients: Clients | None = None
) -> None:
    """Procesa la sede. Nunca lanza: si algo falla, la sede queda en "error" con
    un mensaje simple que empieza con la etapa."""
    clients = clients or default_clients(settings)
    with Session(engine) as session:
        site = session.get(Site, site_id)
        if site is None or site.estado != SiteStatus.PROCESSING or not site.carpeta:
            logger.warning("Sede %s: no hay nada que procesar", site_id)
            return
        carpeta = site.carpeta
    stage = SiteStage.CONSUMPTION
    try:
        target = site_folder(settings.data_dir, carpeta)
        files = uploaded_files(raw_folder(settings.data_dir, carpeta))
        sites = cached_sites(settings.data_dir, exclude=target)
        fingerprints = Fingerprints()

        _set_stage(engine, site_id, stage)
        consumption_source = consumption_stage(files.consumption, target, sites, fingerprints)

        stage = SiteStage.PLAN
        _set_stage(engine, site_id, stage)
        plan_stage(files.plan, target, sites, fingerprints, consumption_source, clients.plan)

        stage = SiteStage.BILLS
        _set_stage(engine, site_id, stage)
        bills_stage(files.bills, target, sites, fingerprints, clients.bills)
        save_fingerprints(fingerprints, target)

        stage = SiteStage.ANALYSIS
        _set_stage(engine, site_id, stage)
        prepared = analyze_site(target, settings.tipo_cambio)

        stage = SiteStage.TEXTS
        _set_stage(engine, site_id, stage)
        prepared.texts = texts_stage(prepared, target, settings.data_dir, clients.texts)

        stage = SiteStage.DONE
        with Session(engine) as session:
            site = session.get(Site, site_id)
            if site is None or site.estado != SiteStatus.PROCESSING:
                return
            save_site(session, site, prepared)
    except Exception as error:  # noqa: BLE001 (el gerente ve un mensaje simple)
        label = LABELS[stage]
        known = _message(error)
        if known is None:
            logger.exception("Sede %d: error inesperado en la etapa %s", site_id, label)
            message = MSG_UNEXPECTED.format(etapa=label.lower())
        else:
            logger.warning("Sede %d: error en la etapa %s: %s", site_id, label, known)
            message = f"{label}: {known}"
        _fail(engine, site_id, message)
        return
    logger.info("Sede %d lista", site_id)
