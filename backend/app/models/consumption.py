"""Tabla consumo_15min (consumo promediado cada 15 minutos)."""

from datetime import datetime

from sqlalchemy import DateTime, Index
from sqlmodel import Field

from app.models.base import TableBase


class Consumption15Min(TableBase, table=True):
    __tablename__ = "consumo_15min"
    __table_args__ = (
        Index("ix_consumo_15min_sede_medidor_ts", "sede_id", "medidor_id", "ts", unique=True),
    )

    sede_id: int = Field(foreign_key="sedes.id")
    medidor_id: int = Field(foreign_key="medidores.id")
    # Inicio del intervalo, sin zona horaria y siempre en hora de Lima (D§3).
    ts: datetime = Field(sa_type=DateTime(timezone=False), nullable=False)
    kw: float
    kvar: float | None = None
    muestras: int  # minutos con dato dentro del intervalo
