"""Rutas de las sedes (D§8). Sin lógica: llaman a services/."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, UploadFile
from sqlmodel import Session

from app.config import Settings, get_settings
from app.db import get_session
from app.schemas.evidencia import Evidencia
from app.schemas.hallazgos import Accion, Hallazgo
from app.schemas.plano import Plano
from app.schemas.plata import Plata
from app.schemas.sedes import SedeCreada, SedeDetalle, SedeResumen
from app.services import pipeline, site_upload, site_views

router = APIRouter(prefix="/sedes", tags=["sedes"])

SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def pipeline_clients(settings: SettingsDep) -> pipeline.Clients:
    """Clientes de IA del procesamiento; las pruebas los reemplazan por respuestas grabadas."""
    return pipeline.default_clients(settings)


@router.get("", response_model=list[SedeResumen])
def list_sites(session: SessionDep, settings: SettingsDep) -> list[SedeResumen]:
    """Mis sedes, de la que más plata puede recuperar a la que menos."""
    return site_views.list_sites(session, settings)


@router.post("", status_code=202, response_model=SedeCreada)
def create_site(
    background: BackgroundTasks,
    session: SessionDep,
    settings: SettingsDep,
    clients: Annotated[pipeline.Clients, Depends(pipeline_clients)],
    nombre: Annotated[str | None, Form()] = None,
    consumo: Annotated[list[UploadFile] | None, File()] = None,
    plano: Annotated[list[UploadFile] | None, File()] = None,
    recibos: Annotated[list[UploadFile] | None, File()] = None,
) -> SedeCreada:
    """Agregar sede: guarda los archivos y los procesa en segundo plano."""
    created = site_upload.create_site(
        session, settings, nombre, list(consumo or []), list(plano or []), list(recibos or [])
    )
    background.add_task(pipeline.run_pipeline, session.get_bind(), settings, created.id, clients)
    return created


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
