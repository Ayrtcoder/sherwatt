"""Respuestas de lectura de una sede (D§8): /sedes, /plata, /fallas, /acciones,
/evidencia y /plano.

Arma los modelos de app/schemas/ con lo que hay en la base. No llama a la IA:
los textos que todavía no redactó el asesor (B14) salen null. Todos los montos
pasan por round_soles.
"""

from collections import defaultdict
from dataclasses import asdict
from typing import Any

from sqlalchemy import func
from sqlmodel import Session, col, select

from app.config import API_PREFIX, Settings
from app.models import (
    Action,
    Bill,
    Equipment,
    Finding,
    FindingCertainty,
    Screen,
    Site,
    SiteStatus,
    Urgency,
)
from app.schemas.evidencia import EVIDENCIA, Evidencia
from app.schemas.hallazgos import Accion, Hallazgo
from app.schemas.plano import ElementoArbol, Plano
from app.schemas.plata import GastoArea, GastoMes, Plata
from app.schemas.sedes import Periodo, SedeDetalle, SedeResumen
from app.services.areas import AreaName, area_for, load_areas
from app.services.billing import cost_by_type, round_soles, total_in_soles
from app.services.billing.stored import load_site_bills
from app.services.errors import ConflictError, NotFoundError
from app.services.site_folder import site_folder

SITE_NOT_FOUND = "No encontramos esa sede."
FINDING_NOT_FOUND = "No encontramos ese hallazgo en esta sede."
SITE_NOT_READY = "La sede todavía se está procesando."

# El reparto por área ya se muestra como por_area y por_mes en /plata (D§8).
AREA_SPLIT_DETECTOR = "reparto_por_area"

URGENCY_ORDER = {Urgency.NOW: 0, Urgency.THIS_MONTH: 1, Urgency.PLAN: 2}
EVIDENCE_DECIMALS = 2
CHART_TYPES = ("serie", "barras")


# --- Ayudas ---------------------------------------------------------------------------


def _soles(value: float | None) -> int | None:
    return None if value is None else round_soles(value)


def _get_site(session: Session, site_id: int) -> Site:
    site = session.get(Site, site_id)
    if site is None:
        raise NotFoundError(SITE_NOT_FOUND)
    return site


def _get_ready_site(session: Session, site_id: int) -> Site:
    site = _get_site(session, site_id)
    if site.estado != SiteStatus.READY:
        raise ConflictError(SITE_NOT_READY)
    return site


def ready_site(session: Session, site_id: int) -> Site:
    """La sede lista para consultar: 404 si no existe, 409 si aún se procesa."""
    return _get_ready_site(session, site_id)


def _site_areas(site: Site, settings: Settings) -> dict[str, AreaName]:
    """Nombres de áreas de la sede (areas.json en su carpeta); sin carpeta, ninguno."""
    if not site.carpeta:
        return {}
    return load_areas(site_folder(settings.data_dir, site.carpeta))


def _findings(session: Session, site_id: int) -> list[Finding]:
    return list(
        session.exec(select(Finding).where(Finding.sede_id == site_id).order_by(Finding.id)).all()
    )


def _finding_key(finding: Finding) -> tuple[bool, float, int]:
    """soles_mes de mayor a menor; los null al final; empate por id."""
    return (finding.soles_mes is None, -(finding.soles_mes or 0.0), finding.id or 0)


def _to_hallazgo(finding: Finding) -> Hallazgo:
    return Hallazgo(
        id=finding.id or 0,
        detector=finding.detector,
        titulo=finding.titulo,
        explicacion=finding.explicacion,
        soles_mes=_soles(finding.soles_mes),
        certeza=finding.certeza,
        nota_certeza=finding.nota_certeza,
        evidencia_url=f"{API_PREFIX}/sedes/{finding.sede_id}/evidencia/{finding.id}",
    )


def _sorted_hallazgos(findings: list[Finding]) -> list[Hallazgo]:
    return [_to_hallazgo(f) for f in sorted(findings, key=_finding_key)]


def _action_key(action: Action) -> tuple[int, bool, float, int]:
    """CA8.1: urgencia; dentro, ahorro de mayor a menor; los null al final; empate por id."""
    return (
        URGENCY_ORDER[action.urgencia],
        action.ahorro_soles_anio is None,
        -(action.ahorro_soles_anio or 0.0),
        action.id or 0,
    )


# --- /sedes ---------------------------------------------------------------------------


def list_sites(session: Session, settings: Settings) -> list[SedeResumen]:
    """GET /sedes: ordenado por recuperable_anio de mayor a menor (empate por id)."""
    sites = session.exec(select(Site).order_by(Site.id)).all()
    faults: dict[int, int] = dict(
        session.exec(
            select(Finding.sede_id, func.count())
            .where(Finding.pantalla == Screen.FAULTS)
            .group_by(Finding.sede_id)
        ).all()
    )
    savings: dict[int, int] = defaultdict(int)
    for action in session.exec(
        select(Action).where(col(Action.ahorro_soles_anio).is_not(None))
    ).all():
        savings[action.sede_id] += round_soles(action.ahorro_soles_anio or 0.0)

    summaries = []
    for site in sites:
        site_id = site.id or 0
        monthly: int | None = None
        if site.estado == SiteStatus.READY:
            bills = load_site_bills(session, site_id)
            if bills:
                total = sum(total_in_soles(b, settings.tipo_cambio) for b in bills)
                monthly = round_soles(total / len(bills))
        summaries.append(
            SedeResumen(
                id=site_id,
                nombre=site.nombre,
                estado=site.estado,
                gasto_mensual_promedio=monthly,
                recuperable_anio=savings[site_id],
                fallas=faults.get(site_id, 0),
            )
        )
    return sorted(summaries, key=lambda s: (-s.recuperable_anio, s.id))


def site_detail(session: Session, site_id: int, settings: Settings) -> SedeDetalle:
    """GET /sedes/{id}: responde también mientras se procesa (muestra el avance)."""
    site = _get_site(session, site_id)
    first, last = session.exec(
        select(func.min(Bill.mes), func.max(Bill.mes)).where(Bill.sede_id == site_id)
    ).one()
    return SedeDetalle(
        id=site.id or 0,
        nombre=site.nombre,
        estado=site.estado,
        etapa=site.etapa,
        error=site.error,
        periodo=None if first is None else Periodo(desde=first, hasta=last),
        tipo_cambio=settings.tipo_cambio,
    )


# --- /plata, /fallas, /acciones ------------------------------------------------------


def money(session: Session, site_id: int, settings: Settings) -> Plata:
    """GET /sedes/{id}/plata."""
    site = _get_ready_site(session, site_id)
    rate = settings.tipo_cambio
    bills = load_site_bills(session, site_id)
    total = sum(total_in_soles(b, rate) for b in bills)
    by_month = [GastoMes(mes=b.mes, **asdict(cost_by_type(b, rate).rounded())) for b in bills]

    findings = _findings(session, site_id)
    split = next((f for f in findings if f.detector == AREA_SPLIT_DETECTOR), None)
    by_area: list[GastoArea] = []
    if split is not None:
        areas = _site_areas(site, settings)
        for item in split.datos.get("por_area", []):
            name = area_for(item["area"], areas)
            by_area.append(
                GastoArea(
                    area=name.area,
                    tablero=name.tablero,
                    soles_mes=round_soles(item["soles_mes"]),
                    porcentaje=round_soles(item["porcentaje"]),
                )
            )
        by_area.sort(key=lambda a: -a.soles_mes)

    cards = [
        f for f in findings if f.pantalla == Screen.MONEY and f.detector != AREA_SPLIT_DETECTOR
    ]
    return Plata(
        total_periodo=round_soles(total),
        promedio_mensual=round_soles(total / len(bills)) if bills else 0,
        por_area=by_area,
        por_mes=by_month,
        hallazgos=_sorted_hallazgos(cards),
        es_estimado=split is None or split.certeza == FindingCertainty.PROBABLE,
    )


def faults(session: Session, site_id: int) -> list[Hallazgo]:
    """GET /sedes/{id}/fallas: soles_mes de mayor a menor, los null al final."""
    _get_ready_site(session, site_id)
    found = [f for f in _findings(session, site_id) if f.pantalla == Screen.FAULTS]
    return _sorted_hallazgos(found)


def actions(session: Session, site_id: int) -> list[Accion]:
    """GET /sedes/{id}/acciones en el orden de CA8.1."""
    _get_ready_site(session, site_id)
    rows = session.exec(select(Action).where(Action.sede_id == site_id)).all()
    return [
        Accion(
            id=a.id or 0,
            hallazgo_id=a.hallazgo_id,
            que_hacer=a.que_hacer,
            quien=a.quien,
            costo=a.costo,
            ahorro_soles_anio=_soles(a.ahorro_soles_anio),
            urgencia=a.urgencia,
        )
        for a in sorted(rows, key=_action_key)
    ]


# --- /evidencia ----------------------------------------------------------------------


def _round_point(y: Any) -> Any:
    return round(float(y), EVIDENCE_DECIMALS) if isinstance(y, int | float) else y


def evidence(session: Session, site_id: int, finding_id: int, settings: Settings) -> Evidencia:
    """GET /sedes/{id}/evidencia/{hallazgo_id}: la evidencia que guardó el detector.

    En gráficos, la serie de un área se llama con su nombre para mostrar (D§8)
    y los puntos llevan hasta 2 decimales.
    """
    site = _get_ready_site(session, site_id)
    finding = session.get(Finding, finding_id)
    if finding is None or finding.sede_id != site_id:
        raise NotFoundError(FINDING_NOT_FOUND)
    data: dict[str, Any] = dict(finding.evidencia)
    if data.get("tipo") in CHART_TYPES:
        areas = _site_areas(site, settings)
        data["series"] = [
            {
                **serie,
                "nombre": area_for(serie["nombre"], areas).area,
                "puntos": [
                    {**point, "y": _round_point(point.get("y"))} for point in serie["puntos"]
                ],
            }
            for serie in data.get("series", [])
        ]
    return EVIDENCIA.validate_python(data)


# --- /plano --------------------------------------------------------------------------


def plan(session: Session, site_id: int) -> Plano:
    """GET /sedes/{id}/plano: árbol de equipos (vacío si la sede no tiene plano.json)."""
    _get_ready_site(session, site_id)
    rows = session.exec(
        select(Equipment).where(Equipment.sede_id == site_id).order_by(Equipment.id)
    ).all()
    # El id del contrato es el código del plano; sin código, el nombre.
    codes = {row.id: row.codigo or row.nombre for row in rows}
    return Plano(
        elementos=[
            ElementoArbol(
                id=codes[row.id],
                nombre=row.nombre,
                tipo=row.tipo,
                padre=codes.get(row.padre_id) if row.padre_id is not None else None,
                potencia_diseno_kw=row.potencia_diseno_kw,
                capacidad_kva=row.capacidad_kva,
                capacidad_kvar=row.capacidad_kvar,
                certeza=row.certeza,
            )
            for row in rows
        ]
    )
