"""Recibos guardados en la base (tablas recibos y cargos_recibo) como BillData."""

from collections import defaultdict

from sqlmodel import Session, col, select

from app.models import Bill, BillCharge
from app.services.billing.models import BillData, ChargeData


def load_site_bills(session: Session, site_id: int) -> list[BillData]:
    """Recibos de una sede, ordenados por mes, para los cálculos de D§5."""
    bills = session.exec(select(Bill).where(Bill.sede_id == site_id).order_by(Bill.mes)).all()
    if not bills:
        return []
    charges: dict[int, list[BillCharge]] = defaultdict(list)
    bill_ids = [bill.id for bill in bills]
    rows = session.exec(
        select(BillCharge).where(col(BillCharge.recibo_id).in_(bill_ids)).order_by(BillCharge.id)
    ).all()
    for charge in rows:
        charges[charge.recibo_id].append(charge)
    return [
        BillData(
            mes=bill.mes,
            proveedor=bill.proveedor,
            potencia_contratada_punta_kw=bill.potencia_contratada_punta_kw,
            potencia_contratada_fuera_punta_kw=bill.potencia_contratada_fuera_punta_kw,
            demanda_max_punta_kw=bill.demanda_max_punta_kw,
            demanda_max_fuera_punta_kw=bill.demanda_max_fuera_punta_kw,
            demanda_coincidente_kw=bill.demanda_coincidente_kw,
            demanda_coincidente_ts=bill.demanda_coincidente_ts,
            energia_mwh=bill.energia_mwh,
            precio_energia_usd_mwh=bill.precio_energia_usd_mwh,
            cargos=[
                ChargeData(
                    concepto=c.concepto,
                    categoria=c.categoria,
                    cantidad=c.cantidad,
                    unidad=c.unidad,
                    precio_unitario=c.precio_unitario,
                    monto=c.monto,
                    moneda=c.moneda,
                    lleva_igv=c.lleva_igv,
                )
                for c in charges[bill.id or 0]
            ],
            total_usd=bill.total_usd or 0.0,
            total_pen=bill.total_pen or 0.0,
        )
        for bill in bills
    ]
