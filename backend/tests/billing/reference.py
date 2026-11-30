"""Carga tests/fixtures/recibos_referencia.json (6 recibos de Salaverry verificados a mano)."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.models.enums import Currency
from app.services.billing.models import BillData, ChargeData

REFERENCE_FILE = Path(__file__).resolve().parent.parent / "fixtures" / "recibos_referencia.json"


@lru_cache
def raw_reference() -> dict[str, Any]:
    return json.loads(REFERENCE_FILE.read_text(encoding="utf-8"))


def _charges(items: list[dict[str, Any]], currency: Currency) -> list[ChargeData]:
    return [
        ChargeData(
            concepto=item["concepto"],
            categoria=item["categoria"],
            cantidad=item.get("cantidad"),
            unidad=item.get("unidad"),
            precio_unitario=item.get("precio_unitario"),
            monto=item["monto"],
            moneda=currency,
            # Los montos van sin IGV; LER y FISE no lo llevan (se_le_suma_igv = false).
            lleva_igv=item.get("se_le_suma_igv", True),
        )
        for item in items
    ]


def to_bill(raw: dict[str, Any]) -> BillData:
    """Convierte un recibo del JSON de referencia a BillData."""
    return BillData(
        mes=raw["mes"],
        proveedor=raw["proveedor"],
        potencia_contratada_punta_kw=raw["potencia_contratada_hp_kw"],
        potencia_contratada_fuera_punta_kw=raw["potencia_contratada_hfp_kw"],
        demanda_max_punta_kw=raw["demanda_max_punta_kw"],
        demanda_max_fuera_punta_kw=raw["demanda_max_fuera_punta_kw"],
        demanda_coincidente_kw=raw["demanda_coincidente_kw"],
        demanda_coincidente_ts=raw["demanda_coincidente_ts"],
        energia_mwh=raw["energia_mwh"],
        energia_punta_mwh=raw["energia_punta_mwh"],
        energia_fuera_punta_mwh=raw["energia_fuera_punta_mwh"],
        precio_energia_usd_mwh=raw["precio_energia_usd_mwh"],
        cargos=[
            *_charges(raw["cargos_usd"], Currency.USD),
            *_charges(raw["cargos_pen"], Currency.PEN),
            *_charges(raw["otros_pen"], Currency.PEN),
        ],
        subtotal_usd=raw["subtotal_usd"],
        subtotal_peajes_pen=raw["subtotal_peajes_pen"],
        total_usd=raw["total_usd"],
        total_pen=raw["total_pen"],
    )


def reference_bills() -> list[BillData]:
    return [to_bill(raw) for raw in raw_reference()["recibos"]]


def reference_exchange_rate() -> float:
    return float(raw_reference()["tipo_cambio_referencia"])
