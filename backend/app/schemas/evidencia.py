"""GET /sedes/{id}/evidencia/{hallazgo_id}: un formato por tipo (D§8)."""

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from app.schemas.base import ContractModel
from app.schemas.sedes import MONTH


class Punto(ContractModel):
    x: str  # etiqueta: fecha, mes, hora o nombre
    y: float | None  # null si falta el dato


class Serie(ContractModel):
    nombre: str
    puntos: list[Punto]


class EvidenciaSerie(ContractModel):
    """Líneas en el tiempo."""

    tipo: Literal["serie"]
    titulo: str
    unidad: str
    series: list[Serie]
    fuente: str


class EvidenciaBarras(ContractModel):
    """Barras: valores con etiqueta y unidad."""

    tipo: Literal["barras"]
    titulo: str
    unidad: str
    series: list[Serie]
    fuente: str


class LineaRecibo(ContractModel):
    mes: str = Field(pattern=MONTH)
    concepto: str  # texto original del recibo
    monto_soles: float  # con IGV


class EvidenciaRecibo(ContractModel):
    tipo: Literal["recibo"]
    titulo: str
    lineas: list[LineaRecibo]
    fuente: str


class ElementoPlano(ContractModel):
    elemento: str
    valor_diseno: float
    valor_medido: float | None  # null si el elemento no tiene sensor
    unidad: str


class EvidenciaPlano(ContractModel):
    tipo: Literal["plano"]
    titulo: str
    elementos: list[ElementoPlano]
    fuente: str


Evidencia = Annotated[
    EvidenciaSerie | EvidenciaBarras | EvidenciaRecibo | EvidenciaPlano,
    Field(discriminator="tipo"),
]

EVIDENCIA = TypeAdapter(Evidencia)
