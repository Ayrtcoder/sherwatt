"""Tablas recibos y cargos_recibo."""

from datetime import datetime

from sqlalchemy import DateTime, UniqueConstraint
from sqlmodel import Field

from app.models.base import TableBase, enum_type
from app.models.enums import ChargeCategory, Currency


class Bill(TableBase, table=True):
    __tablename__ = "recibos"
    __table_args__ = (UniqueConstraint("sede_id", "mes", name="uq_recibos_sede_mes"),)

    sede_id: int = Field(foreign_key="sedes.id", index=True)
    mes: str = Field(max_length=7)  # AAAA-MM
    proveedor: str | None = None
    energia_mwh: float | None = None
    precio_energia_usd_mwh: float | None = None
    demanda_coincidente_kw: float | None = None
    # Fecha y hora que indica el recibo: es el fin del intervalo de 15 minutos.
    demanda_coincidente_ts: datetime | None = Field(default=None, sa_type=DateTime(timezone=False))
    demanda_max_punta_kw: float | None = None
    demanda_max_fuera_punta_kw: float | None = None
    potencia_contratada_punta_kw: float | None = None
    potencia_contratada_fuera_punta_kw: float | None = None
    total_usd: float | None = None  # "Total a pagar" en USD, con IGV
    total_pen: float | None = None  # "Total a pagar" en S/, con IGV
    valido: bool = False


class BillCharge(TableBase, table=True):
    __tablename__ = "cargos_recibo"

    recibo_id: int = Field(foreign_key="recibos.id", index=True)
    concepto: str  # texto original del recibo
    categoria: ChargeCategory = Field(sa_type=enum_type(ChargeCategory), nullable=False)
    cantidad: float | None = None
    unidad: str | None = None
    precio_unitario: float | None = None
    monto: float  # sin IGV
    moneda: Currency = Field(sa_type=enum_type(Currency), nullable=False)
    lleva_igv: bool  # si al monto se le suma IGV (LER y FISE, por ejemplo, no)
