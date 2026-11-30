"""Cálculos con los cargos del recibo (D§5). Todas las cifras en soles llevan IGV."""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.config import IGV
from app.models.enums import ChargeCategory, Currency
from app.services.billing.models import BillData, ChargeData

# R4: tolerancia para que la suma de cargos coincida con el total del recibo.
TOLERANCE_USD = 1.0
TOLERANCE_PEN = 1.0


@dataclass(frozen=True)
class BillValidation:
    """Resultado de comparar la suma de cargos con los totales del recibo."""

    valid: bool
    computed_usd: float
    computed_pen: float
    diff_usd: float  # calculado − total del recibo
    diff_pen: float


@dataclass(frozen=True)
class CostByType:
    """Gasto del mes por tipo de cobro, en soles con IGV (pantalla de plata)."""

    electricidad: float
    demanda: float
    multas: float
    otros: float
    total: float

    def rounded(self) -> "CostByTypeSoles":
        """En soles enteros: se redondean el total y las tres primeras partes, y
        otros = total redondeado − las tres, para que la suma siempre cuadre."""
        total = round_soles(self.total)
        electricity = round_soles(self.electricidad)
        demand = round_soles(self.demanda)
        fines = round_soles(self.multas)
        return CostByTypeSoles(
            electricidad=electricity,
            demanda=demand,
            multas=fines,
            otros=total - electricity - demand - fines,
            total=total,
        )


@dataclass(frozen=True)
class CostByTypeSoles:
    """Gasto del mes por tipo de cobro, en soles enteros (para la API)."""

    electricidad: int
    demanda: int
    multas: int
    otros: int
    total: int


def round_soles(value: float) -> int:
    """Redondea al sol entero más cercano; ,5 sube (no al par, como round())."""
    return int(Decimal(repr(value)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def charge_with_igv(charge: ChargeData) -> float:
    """Monto del cargo con IGV, en su propia moneda."""
    return charge.monto * (1 + IGV) if charge.lleva_igv else charge.monto


def charge_in_soles(charge: ChargeData, exchange_rate: float) -> float:
    """Monto del cargo en soles con IGV."""
    rate = exchange_rate if charge.moneda == Currency.USD else 1.0
    return charge_with_igv(charge) * rate


def total_in_soles(bill: BillData, exchange_rate: float) -> float:
    """Total del recibo en soles: total_usd × tipo de cambio + total_pen."""
    return bill.total_usd * exchange_rate + bill.total_pen


def validate_bill(bill: BillData) -> BillValidation:
    """La suma de los cargos (con IGV) debe coincidir con cada total (± 1)."""
    computed = {currency: 0.0 for currency in Currency}
    for charge in bill.cargos:
        computed[charge.moneda] += charge_with_igv(charge)
    diff_usd = computed[Currency.USD] - bill.total_usd
    diff_pen = computed[Currency.PEN] - bill.total_pen
    valid = abs(diff_usd) <= TOLERANCE_USD and abs(diff_pen) <= TOLERANCE_PEN
    return BillValidation(
        valid=valid,
        computed_usd=computed[Currency.USD],
        computed_pen=computed[Currency.PEN],
        diff_usd=diff_usd,
        diff_pen=diff_pen,
    )


def cost_by_type(bill: BillData, exchange_rate: float) -> CostByType:
    """Electricidad, demanda y multas por categoría; otros = total − las tres."""
    by_category = {category: 0.0 for category in ChargeCategory}
    for charge in bill.cargos:
        by_category[charge.categoria] += charge_in_soles(charge, exchange_rate)
    total = total_in_soles(bill, exchange_rate)
    electricity = by_category[ChargeCategory.ENERGY]
    demand = by_category[ChargeCategory.DEMAND]
    fines = by_category[ChargeCategory.REACTIVE]
    return CostByType(
        electricidad=electricity,
        demanda=demand,
        multas=fines,
        otros=total - electricity - demand - fines,
        total=total,
    )


def concept_words(text: str) -> set[str]:
    """Palabras del texto, sin mayúsculas ni tildes."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return set(re.findall(r"[a-z0-9]+", plain.lower()))


def is_peak_capacity_charge(concepto: str) -> bool:
    """Potencia de punta: "potencia" y ("hp" o "punta"), sin "fuera" ni "hfp"."""
    words = concept_words(concepto)
    return "potencia" in words and bool(words & {"hp", "punta"}) and not words & {"fuera", "hfp"}


def is_main_toll_charge(concepto: str) -> bool:
    """Peaje: "peaje" y "principal"."""
    return {"peaje", "principal"} <= concept_words(concepto)


def _single_unit_price(bill: BillData, matches: Callable[[str], bool]) -> float | None:
    """Precio unitario del único cargo que cumple `matches`; None si no hay uno solo."""
    found = [c for c in bill.cargos if matches(c.concepto)]
    if len(found) != 1 or found[0].precio_unitario is None:
        return None
    return found[0].precio_unitario


def peak_kw_value(bill: BillData, exchange_rate: float) -> float | None:
    """Valor de 1 kW de demanda en horario caro, al mes, en soles con IGV.

    (precio Potencia HP en USD × tipo de cambio + precio Peaje Principal en S/) × 1,18.
    Si no hay exactamente un cargo de cada uno con su precio, devuelve None.
    """
    capacity = _single_unit_price(bill, is_peak_capacity_charge)
    toll = _single_unit_price(bill, is_main_toll_charge)
    if capacity is None or toll is None:
        return None
    return (capacity * exchange_rate + toll) * (1 + IGV)
