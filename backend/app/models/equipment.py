"""Tabla equipos (árbol del plano eléctrico)."""

from sqlmodel import Field

from app.models.base import TableBase, enum_type
from app.models.enums import EquipmentCertainty, EquipmentType


class Equipment(TableBase, table=True):
    __tablename__ = "equipos"

    sede_id: int = Field(foreign_key="sedes.id", index=True)
    codigo: str | None = None  # como aparece en el plano (id de /plano)
    nombre: str  # para mostrar
    tipo: EquipmentType = Field(sa_type=enum_type(EquipmentType), nullable=False)
    padre_id: int | None = Field(default=None, foreign_key="equipos.id")
    potencia_diseno_kw: float | None = None
    capacidad_kva: float | None = None  # transformadores
    capacidad_kvar: float | None = None  # bancos de condensadores
    medidor_id: int | None = Field(default=None, foreign_key="medidores.id")
    certeza: EquipmentCertainty = Field(sa_type=enum_type(EquipmentCertainty), nullable=False)
    fuente: str | None = None  # hoja del plano
