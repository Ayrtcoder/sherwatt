"""GET /sedes/{id}/plata (D§8)."""

from pydantic import Field

from app.schemas.base import ContractModel
from app.schemas.hallazgos import Hallazgo
from app.schemas.sedes import MONTH


class GastoArea(ContractModel):
    area: str  # nombre para mostrar
    tablero: str | None  # código del tablero del plano; null en "Sin medir"
    soles_mes: int
    porcentaje: int


class GastoMes(ContractModel):
    mes: str = Field(pattern=MONTH)
    electricidad: int
    demanda: int
    multas: int
    otros: int
    total: int


class Plata(ContractModel):
    total_periodo: int
    promedio_mensual: int
    por_area: list[GastoArea]
    por_mes: list[GastoMes]
    hallazgos: list[Hallazgo]  # pantalla plata, sin reparto_por_area
    es_estimado: bool
