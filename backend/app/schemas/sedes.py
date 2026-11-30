"""Respuestas de /sedes (D§8)."""

from pydantic import Field

from app.models.enums import SiteStage, SiteStatus
from app.schemas.base import ContractModel

MONTH = r"^\d{4}-\d{2}$"


class SedeResumen(ContractModel):
    """Un elemento de GET /sedes."""

    id: int
    nombre: str
    estado: SiteStatus
    gasto_mensual_promedio: int | None  # null mientras se procesa
    recuperable_anio: int  # suma de ahorros conocidos; los null no suman
    fallas: int


class SedeCreada(ContractModel):
    """Respuesta 202 de POST /sedes."""

    id: int
    estado: SiteStatus
    etapa: SiteStage


class Periodo(ContractModel):
    desde: str = Field(pattern=MONTH)
    hasta: str = Field(pattern=MONTH)


class SedeDetalle(ContractModel):
    """GET /sedes/{id}."""

    id: int
    nombre: str
    estado: SiteStatus
    etapa: SiteStage
    error: str | None
    periodo: Periodo | None
    tipo_cambio: float
