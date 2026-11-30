"""Hallazgos y acciones (D§8: /fallas, /acciones y la lista de /plata)."""

from app.models.enums import FindingCertainty, Urgency
from app.schemas.base import ContractModel


class Hallazgo(ContractModel):
    id: int
    detector: str
    titulo: str | None  # null hasta que lo redacte el asesor (B14)
    explicacion: str | None
    soles_mes: int | None  # null: "Sin costo directo"
    certeza: FindingCertainty
    nota_certeza: str | None
    evidencia_url: str


class Accion(ContractModel):
    id: int
    hallazgo_id: int
    que_hacer: str | None  # null hasta que lo redacte el asesor
    quien: str | None
    costo: str | None  # null: "Por cotizar"
    ahorro_soles_anio: int | None  # null: "Ahorro por estimar"
    urgencia: Urgency
