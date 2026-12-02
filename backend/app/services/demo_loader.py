"""Carga en la base una sede ya procesada en DATA_DIR/procesado/<carpeta>/ (B12).

No llama a la IA: usa el consumo procesado, los recibos ya leídos y corre los
detectores. Lo usa scripts/cargar_demo.py.
"""

import json
import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from sqlalchemy import insert
from sqlmodel import Session, select

from app.models import (
    Bill,
    BillCharge,
    Consumption15Min,
    Equipment,
    Meter,
    MonthlyEnergy,
    Site,
    SiteStage,
    SiteStatus,
)
from app.models.base import utc_now
from app.services.agents.advisor import read_candidate
from app.services.agents.advisor_context import VisibleNames
from app.services.areas import load_areas
from app.services.billing import validate_bill
from app.services.billing.models import BillData
from app.services.billing.processed import load_bills
from app.services.detectors import SedeContext, run_all
from app.services.detectors.base import HallazgoData
from app.services.detectors.storage import save_findings
from app.services.ingestion.processed import ProcessedConsumption, load_processed
from app.services.plan.models import PlanData
from app.services.plan.processed import load_plan
from app.services.site_folder import processed_root, site_folder

logger = logging.getLogger(__name__)

SITE_FILE = "sede.json"
TEXTS_FILE = "textos.json"


class SiteInfo(BaseModel):
    """Contenido de sede.json (D§2)."""

    nombre: str


def demo_folders(data_dir: Path) -> list[str]:
    """Carpetas de DATA_DIR/procesado/ que tienen sede.json, en orden alfabético."""
    root = processed_root(data_dir)
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and (p / SITE_FILE).exists())


def _number(value: Any) -> float | None:
    """NaN (celda vacía) → None."""
    if value is None:
        return None
    number = float(value)
    return None if math.isnan(number) else number


def _save_meters(session: Session, site_id: int, processed: ProcessedConsumption) -> dict[str, int]:
    """Guarda los medidores y devuelve su id por nombre."""
    rows = {
        m.name: Meter(
            sede_id=site_id,
            nombre=m.name,
            tablero=m.board,
            unidad_original=m.unit,
            es_general=m.is_general,
            grupo_completo=m.group_complete,
        )
        for m in processed.meters
    }
    session.add_all(rows.values())
    session.flush()
    ids = {name: row.id for name, row in rows.items() if row.id is not None}
    # Las referencias a otros medidores van por nombre en medidores.json.
    for m in processed.meters:
        row = rows[m.name]
        row.duplicado_de = ids[m.duplicate_of] if m.duplicate_of else None
        row.padre_id = ids[m.parent] if m.parent else None
    session.flush()
    return ids


def _save_consumption(
    session: Session, site_id: int, meter_ids: dict[str, int], processed: ProcessedConsumption
) -> None:
    created = utc_now()
    consumption = [
        {
            "sede_id": site_id,
            "medidor_id": meter_ids[row.meter],
            "ts": row.ts.to_pydatetime(),
            "kw": float(row.kw),
            "kvar": _number(row.kvar),
            "muestras": int(row.muestras),
            "creado_en": created,
        }
        for row in processed.consumption.itertuples(index=False)
    ]
    if consumption:
        session.execute(insert(Consumption15Min), consumption)
    energy = [
        {
            "sede_id": site_id,
            "medidor_id": meter_ids[row.meter],
            "mes": row.mes,
            "kwh": _number(row.kwh),
            "kvarh": _number(row.kvarh),
            "creado_en": created,
        }
        for row in processed.monthly_energy.itertuples(index=False)
    ]
    if energy:
        session.execute(insert(MonthlyEnergy), energy)


def _save_bills(session: Session, site_id: int, bills: list[BillData]) -> None:
    for data in bills:
        bill = Bill(
            sede_id=site_id,
            mes=data.mes,
            proveedor=data.proveedor,
            energia_mwh=data.energia_mwh,
            precio_energia_usd_mwh=data.precio_energia_usd_mwh,
            demanda_coincidente_kw=data.demanda_coincidente_kw,
            demanda_coincidente_ts=data.demanda_coincidente_ts,
            demanda_max_punta_kw=data.demanda_max_punta_kw,
            demanda_max_fuera_punta_kw=data.demanda_max_fuera_punta_kw,
            potencia_contratada_punta_kw=data.potencia_contratada_punta_kw,
            potencia_contratada_fuera_punta_kw=data.potencia_contratada_fuera_punta_kw,
            total_usd=data.total_usd,
            total_pen=data.total_pen,
            valido=validate_bill(data).valid,
        )
        session.add(bill)
        session.flush()
        session.add_all(
            BillCharge(
                recibo_id=bill.id,
                concepto=charge.concepto,
                categoria=charge.categoria,
                cantidad=charge.cantidad,
                unidad=charge.unidad,
                precio_unitario=charge.precio_unitario,
                monto=charge.monto,
                moneda=charge.moneda,
                lleva_igv=charge.lleva_igv,
            )
            for charge in data.cargos
        )


def _save_equipment(
    session: Session, site_id: int, meter_ids: dict[str, int], plan: PlanData
) -> int:
    """Guarda los elementos del plano en equipos (D§2.1). Las celdas de media
    tensión no se cargan: un padre que es celda queda null. Devuelve cuántos."""
    rows: dict[str, Equipment] = {}
    for element in plan.elementos:
        kind = element.equipment_type
        if kind is None:
            continue
        rows[element.codigo] = Equipment(
            sede_id=site_id,
            codigo=element.codigo,
            nombre=element.nombre,
            tipo=kind,
            potencia_diseno_kw=element.potencia_diseno_kw,
            capacidad_kva=element.capacidad_kva,
            capacidad_kvar=element.capacidad_kvar,
            medidor_id=meter_ids.get(element.medidor) if element.medidor else None,
            certeza=element.certeza,
            fuente=element.lamina,
        )
    session.add_all(rows.values())
    session.flush()
    for element in plan.elementos:
        row = rows.get(element.codigo)
        parent = rows.get(element.padre) if element.padre else None
        if row is not None and parent is not None:
            row.padre_id = parent.id
    session.flush()
    return len(rows)


def load_context(source: Path, exchange_rate: float) -> tuple[ProcessedConsumption, SedeContext]:
    """Lee los mismos datos para la demo y para la redacción de una sede."""
    processed = load_processed(source)
    bills = sorted(load_bills(source), key=lambda bill: bill.mes)
    plan = load_plan(source)
    return processed, SedeContext.from_processed(
        processed, bills, exchange_rate=exchange_rate, plan=plan
    )


@dataclass
class PreparedSite:
    """Todo lo que se guardará de una sede, ya calculado en memoria."""

    processed: ProcessedConsumption
    context: SedeContext
    findings: list[HallazgoData]
    names: VisibleNames
    texts: list[dict[str, str | None]] | None = None  # None: textos base del detector


def analyze_site(source: Path, exchange_rate: float) -> PreparedSite:
    """Lee los archivos procesados de la carpeta y corre los detectores (sin textos)."""
    processed, context = load_context(source, exchange_rate)
    findings = run_all(context)
    names = VisibleNames.from_site(context.plan, load_areas(source))
    return PreparedSite(processed, context, findings, names)


def approved_texts(path: Path, prepared: PreparedSite) -> list[dict[str, str | None]]:
    """Textos de un textos.json aprobado para estos hallazgos. Lanza TextError si no sirve."""
    _, texts = read_candidate(path, prepared.findings, prepared.names)
    return texts


def prepare_site(source: Path, exchange_rate: float) -> PreparedSite:
    """Analiza la sede y agrega sus textos aprobados, si existen."""
    prepared = analyze_site(source, exchange_rate)
    if (source / TEXTS_FILE).exists():
        prepared.texts = approved_texts(source / TEXTS_FILE, prepared)
    else:
        logger.warning(
            "Falta textos.json en %s. Se cargarán los textos base de los detectores.", source.name
        )
    return prepared


def save_site(session: Session, site: Site, prepared: PreparedSite) -> Site:
    """Guarda los datos de la sede y la deja lista, todo en una sola transacción."""
    if site.id is None:
        session.add(site)
        session.flush()
    if site.id is None:  # para el verificador de tipos
        raise RuntimeError("La base no asignó id a la sede.")
    bills, plan = prepared.context.bills, prepared.context.plan

    meter_ids = _save_meters(session, site.id, prepared.processed)
    _save_consumption(session, site.id, meter_ids, prepared.processed)
    _save_bills(session, site.id, bills)
    equipment = _save_equipment(session, site.id, meter_ids, plan) if plan else 0

    site.estado = SiteStatus.READY
    site.etapa = SiteStage.DONE
    site.error = None
    session.add(site)
    save_findings(session, site.id, prepared.findings, prepared.texts)  # hace el commit
    session.refresh(site)
    logger.info(
        "Sede %r cargada: %d medidores, %d recibos, %d equipos del plano, %d hallazgos",
        site.nombre,
        len(meter_ids),
        len(bills),
        equipment,
        len(prepared.findings),
    )
    return site


def load_site(session: Session, data_dir: Path, carpeta: str, exchange_rate: float) -> Site:
    """Carga la sede con sus textos aprobados, si existen."""
    source = site_folder(data_dir, carpeta)
    info = SiteInfo.model_validate(json.loads((source / SITE_FILE).read_text(encoding="utf-8")))
    prepared = prepare_site(source, exchange_rate)
    return save_site(session, Site(nombre=info.nombre, carpeta=carpeta), prepared)


def has_sites(session: Session) -> bool:
    """True si la base ya tiene alguna sede."""
    return session.exec(select(Site.id).limit(1)).first() is not None
