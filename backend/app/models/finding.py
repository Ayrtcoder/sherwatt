"""Tablas hallazgos y acciones."""

from typing import Any

from sqlalchemy import JSON
from sqlmodel import Field

from app.models.base import TableBase, enum_type
from app.models.enums import FindingCertainty, Screen, Urgency


class Finding(TableBase, table=True):
    __tablename__ = "hallazgos"

    sede_id: int = Field(foreign_key="sedes.id", index=True)
    detector: str
    pantalla: Screen = Field(sa_type=enum_type(Screen), nullable=False)
    # Los textos los redacta el asesor después del análisis (D§2, pasos 4 y 5).
    titulo: str | None = None
    explicacion: str | None = None
    soles_mes: float | None = None
    certeza: FindingCertainty = Field(sa_type=enum_type(FindingCertainty), nullable=False)
    nota_certeza: str | None = None
    # Ningún hallazgo se guarda sin evidencia (regla 4 de AGENTS.md).
    # none_as_null: un None se guarda como NULL (y lo rechaza NOT NULL), no como "null".
    evidencia: dict[str, Any] = Field(sa_type=JSON(none_as_null=True), nullable=False)
    datos: dict[str, Any] = Field(
        default_factory=dict, sa_type=JSON(none_as_null=True), nullable=False
    )


class Action(TableBase, table=True):
    __tablename__ = "acciones"

    sede_id: int = Field(foreign_key="sedes.id", index=True)
    hallazgo_id: int = Field(foreign_key="hallazgos.id", index=True)
    # La urgencia la decide el detector en Python (CA8.1 no depende de la IA).
    urgencia: Urgency = Field(sa_type=enum_type(Urgency), nullable=False)
    # Textos redactados por el asesor; vacíos hasta entonces.
    que_hacer: str | None = None
    quien: str | None = None
    costo: str | None = None  # texto o "por cotizar"
    ahorro_soles_anio: float | None = None  # null = ahorro desconocido
