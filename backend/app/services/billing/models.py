"""Datos de un recibo de luz (D§5). Es también la salida del lector de recibos (B7)."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import ChargeCategory, Currency


class ChargeData(BaseModel):
    """Un cargo del recibo. El monto va sin IGV."""

    concepto: str = Field(description="Texto del cargo tal como aparece en el recibo")
    categoria: ChargeCategory
    cantidad: float | None = None
    unidad: str | None = None
    precio_unitario: float | None = None
    monto: float
    moneda: Currency
    lleva_igv: bool = Field(default=True, description="Si al monto se le suma IGV")


class BillData(BaseModel):
    """Un recibo mensual con sus cargos y totales."""

    mes: str = Field(pattern=r"^\d{4}-\d{2}$", description="AAAA-MM")
    proveedor: str | None = None
    potencia_contratada_punta_kw: float | None = None
    potencia_contratada_fuera_punta_kw: float | None = None
    demanda_max_punta_kw: float | None = None
    demanda_max_fuera_punta_kw: float | None = None
    demanda_coincidente_kw: float | None = None
    # Fecha y hora que imprime el recibo: fin del intervalo de 15 minutos.
    demanda_coincidente_ts: datetime | None = None
    energia_mwh: float | None = None
    energia_punta_mwh: float | None = None
    energia_fuera_punta_mwh: float | None = None
    precio_energia_usd_mwh: float | None = None
    cargos: list[ChargeData]
    subtotal_usd: float | None = None
    subtotal_peajes_pen: float | None = None
    total_usd: float = Field(description='"Total a pagar" en USD, con IGV')
    total_pen: float = Field(description='"Total a pagar" en S/, con IGV')
