"""Tabla energia_mensual (energía del mes según los contadores, D§4 paso 7)."""

from sqlalchemy import UniqueConstraint
from sqlmodel import Field

from app.models.base import TableBase


class MonthlyEnergy(TableBase, table=True):
    __tablename__ = "energia_mensual"
    __table_args__ = (
        UniqueConstraint(
            "sede_id", "medidor_id", "mes", name="uq_energia_mensual_sede_medidor_mes"
        ),
    )

    sede_id: int = Field(foreign_key="sedes.id", index=True)
    medidor_id: int = Field(foreign_key="medidores.id")
    mes: str = Field(max_length=7)  # AAAA-MM
    kwh: float | None = None  # null = contador no confiable
    kvarh: float | None = None  # solo reactiva inductiva; null = contador no confiable
