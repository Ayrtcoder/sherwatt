"""Rutas de lectura de las sedes (D§8). Sin lógica: llaman a services/site_views.py."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel import Session

from app.config import Settings, get_settings
from app.db import get_session
from app.schemas.evidencia import Evidencia
from app.schemas.hallazgos import Accion, Hallazgo
from app.schemas.plano import Plano
from app.schemas.plata import Plata
from app.schemas.sedes import SedeDetalle, SedeResumen
from app.services import site_views

router = APIRouter(prefix="/sedes", tags=["sedes"])

SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.get("", response_model=list[SedeResumen])
def list_sites(session: SessionDep, settings: SettingsDep) -> list[SedeResumen]:
    """Mis sedes, de la que más plata puede recuperar a la que menos."""
    return site_views.list_sites(session, settings)


@router.get("/{site_id}", response_model=SedeDetalle)
def site_detail(site_id: int, session: SessionDep, settings: SettingsDep) -> SedeDetalle:
    """Datos de una sede y el avance de su procesamiento."""
    return site_views.site_detail(session, site_id, settings)


@router.get("/{site_id}/plata", response_model=Plata)
def money(site_id: int, session: SessionDep, settings: SettingsDep) -> Plata:
    """¿En qué se va tu plata?"""
    return site_views.money(session, site_id, settings)


@router.get("/{site_id}/fallas", response_model=list[Hallazgo])
def faults(site_id: int, session: SessionDep) -> list[Hallazgo]:
    """Lo que está fallando."""
    return site_views.faults(session, site_id)


@router.get("/{site_id}/acciones", response_model=list[Accion])
def actions(site_id: int, session: SessionDep) -> list[Accion]:
    """Qué hacer, por urgencia."""
    return site_views.actions(session, site_id)


@router.get("/{site_id}/evidencia/{finding_id}", response_model=Evidencia)
def evidence(
    site_id: int, finding_id: int, session: SessionDep, settings: SettingsDep
) -> Evidencia:
    """Datos para graficar la prueba de un hallazgo."""
    return site_views.evidence(session, site_id, finding_id, settings)


@router.get("/{site_id}/plano", response_model=Plano)
def plan(site_id: int, session: SessionDep) -> Plano:
    """Árbol del plano eléctrico."""
    return site_views.plan(session, site_id)
