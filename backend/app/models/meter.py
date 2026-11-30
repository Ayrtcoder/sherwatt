"""Tabla medidores."""

from sqlalchemy import UniqueConstraint
from sqlmodel import Field

from app.models.base import TableBase, enum_type
from app.models.enums import PowerUnit


class Meter(TableBase, table=True):
    __tablename__ = "medidores"
    __table_args__ = (UniqueConstraint("sede_id", "nombre", name="uq_medidores_sede_nombre"),)

    sede_id: int = Field(foreign_key="sedes.id", index=True)
    nombre: str  # como aparece en el CSV
    tablero: str | None = None  # columna Tablero del CSV
    unidad_original: PowerUnit = Field(sa_type=enum_type(PowerUnit), nullable=False)
    duplicado_de: int | None = Field(default=None, foreign_key="medidores.id")
    # Jerarquía del tablero (D§4 paso 5).
    es_general: bool = False
    padre_id: int | None = Field(default=None, foreign_key="medidores.id")
    grupo_completo: bool = False  # solo tiene sentido en el general
