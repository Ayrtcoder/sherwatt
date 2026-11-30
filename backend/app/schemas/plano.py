"""GET /sedes/{id}/plano (D§8)."""

from app.models.enums import EquipmentCertainty, EquipmentType
from app.schemas.base import ContractModel


class ElementoArbol(ContractModel):
    id: str  # código como aparece en el plano
    nombre: str  # nombre para mostrar
    tipo: EquipmentType
    padre: str | None
    potencia_diseno_kw: float | None
    capacidad_kva: float | None  # transformadores
    capacidad_kvar: float | None  # bancos de condensadores
    certeza: EquipmentCertainty


class Plano(ContractModel):
    elementos: list[ElementoArbol]
