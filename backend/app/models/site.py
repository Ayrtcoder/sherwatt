"""Tabla sedes."""

from sqlmodel import Field

from app.models.base import TableBase, enum_type
from app.models.enums import SiteStage, SiteStatus


class Site(TableBase, table=True):
    __tablename__ = "sedes"

    nombre: str
    estado: SiteStatus = Field(
        default=SiteStatus.PROCESSING, sa_type=enum_type(SiteStatus), nullable=False
    )
    etapa: SiteStage = Field(
        default=SiteStage.CONSUMPTION, sa_type=enum_type(SiteStage), nullable=False
    )
    error: str | None = None
    potencia_contratada_kw: float | None = None
    moneda_base: str = "PEN"
    # Carpeta en data/procesado/. La genera el backend, nunca el usuario (D§3);
    # se lee solo con services/site_folder.py.
    carpeta: str | None = None
