"""Pruebas de facturación (B5) con los 6 recibos de referencia de Salaverry."""

import pytest
from pydantic import ValidationError

from app.models.enums import ChargeCategory, Currency
from app.services.billing import (
    BillData,
    ChargeData,
    CostByType,
    cost_by_type,
    peak_kw_value,
    round_soles,
    total_in_soles,
    validate_bill,
)
from app.services.billing.calculations import is_main_toll_charge, is_peak_capacity_charge
from tests.billing.reference import raw_reference, reference_bills, reference_exchange_rate

TC = reference_exchange_rate()  # 3,45
BILLS = {bill.mes: bill for bill in reference_bills()}
RAW = {raw["mes"]: raw for raw in raw_reference()["recibos"]}


def test_reference_has_six_months() -> None:
    assert list(BILLS) == [f"2026-{m:02d}" for m in range(4, 10)]
    assert TC == 3.45


# --- Validación de la suma de cargos (R4) ---------------------------------------------


@pytest.mark.parametrize("mes", sorted(BILLS))
def test_six_bills_pass_validation(mes: str) -> None:
    """CA4.1."""
    validation = validate_bill(BILLS[mes])
    assert validation.valid, (validation.diff_usd, validation.diff_pen)
    assert abs(validation.diff_usd) <= 0.02
    assert abs(validation.diff_pen) <= 0.02


def test_missing_charge_makes_bill_invalid() -> None:
    bill = BILLS["2026-09"]
    without_reactive = bill.model_copy(
        update={"cargos": [c for c in bill.cargos if c.categoria != ChargeCategory.REACTIVE]}
    )
    validation = validate_bill(without_reactive)
    assert not validation.valid
    assert validation.diff_pen == pytest.approx(-976.12 * 1.18, abs=0.02)


def test_igv_on_ler_would_break_validation() -> None:
    """LER y FISE no llevan IGV: si se les sumara, el total no cuadra."""
    bill = BILLS["2026-04"]
    wrong = bill.model_copy(
        update={"cargos": [c.model_copy(update={"lleva_igv": True}) for c in bill.cargos]}
    )
    assert not validate_bill(wrong).valid


def _one_charge_bill(monto: float, total_pen: float) -> BillData:
    charge = ChargeData(
        concepto="Cargo", categoria="otros", monto=monto, moneda=Currency.PEN, lleva_igv=False
    )
    return BillData(mes="2026-01", cargos=[charge], total_usd=0.0, total_pen=total_pen)


def test_tolerance_is_one_sol() -> None:
    assert validate_bill(_one_charge_bill(100.0, 101.0)).valid
    assert not validate_bill(_one_charge_bill(100.0, 101.02)).valid


# --- Total en soles -------------------------------------------------------------------


@pytest.mark.parametrize("mes", sorted(BILLS))
def test_total_in_soles_matches_reference(mes: str) -> None:
    expected = RAW[mes]["total_soles_con_tc_referencia"]
    assert total_in_soles(BILLS[mes], TC) == pytest.approx(expected, abs=0.01)


def test_september_total_is_about_192_600() -> None:
    """CA6.2."""
    assert total_in_soles(BILLS["2026-09"], TC) == pytest.approx(192_600, rel=0.01)


def test_monthly_average_is_about_143_800() -> None:
    """CA1.2."""
    average = sum(total_in_soles(b, TC) for b in BILLS.values()) / len(BILLS)
    assert average == pytest.approx(143_800, rel=0.02)


# --- Por tipo de cobro ----------------------------------------------------------------


def test_april_cost_by_type_with_cents() -> None:
    """D§5: 35 604,48 / 49 460,49 / 1 354,63 / 15 049,00 / 101 468,60."""
    cost = cost_by_type(BILLS["2026-04"], TC)
    assert cost.electricidad == pytest.approx(35_604.48, abs=0.01)
    assert cost.demanda == pytest.approx(49_460.49, abs=0.01)
    assert cost.multas == pytest.approx(1_354.63, abs=0.01)
    assert cost.otros == pytest.approx(15_049.00, abs=0.01)
    assert cost.total == pytest.approx(101_468.60, abs=0.01)


def test_april_cost_by_type_in_whole_soles() -> None:
    """D§5 y ejemplo de D§8: 35 604 / 49 460 / 1 355 / 15 050 / 101 469."""
    rounded = cost_by_type(BILLS["2026-04"], TC).rounded()
    assert (rounded.electricidad, rounded.demanda, rounded.multas, rounded.otros) == (
        35_604,
        49_460,
        1_355,
        15_050,
    )
    assert rounded.total == 101_469


@pytest.mark.parametrize("mes", sorted(BILLS))
def test_whole_soles_always_add_up(mes: str) -> None:
    rounded = cost_by_type(BILLS[mes], TC).rounded()
    assert rounded.electricidad + rounded.demanda + rounded.multas + rounded.otros == rounded.total
    assert rounded.total == round_soles(total_in_soles(BILLS[mes], TC))


def test_rounded_parts_add_up_even_when_rounding_errors_accumulate() -> None:
    cost = CostByType(electricidad=10.4, demanda=10.4, multas=10.4, otros=0.0, total=31.2)
    rounded = cost.rounded()
    # Las tres partes bajan a 10, el total a 31: otros absorbe la diferencia.
    assert (rounded.electricidad, rounded.demanda, rounded.multas, rounded.otros) == (10, 10, 10, 1)
    assert rounded.total == 31


@pytest.mark.parametrize(
    ("value", "expected"), [(0.5, 1), (1.5, 2), (2.5, 3), (2.4999, 2), (-0.4, 0)]
)
def test_round_soles_half_goes_up(value: float, expected: int) -> None:
    assert round_soles(value) == expected


@pytest.mark.parametrize("mes", sorted(BILLS))
def test_cost_by_type_always_adds_up(mes: str) -> None:
    cost = cost_by_type(BILLS[mes], TC)
    parts = cost.electricidad + cost.demanda + cost.multas + cost.otros
    assert parts == pytest.approx(cost.total, abs=1e-6)
    assert min(cost.electricidad, cost.demanda, cost.multas, cost.otros) > 0


# --- Valor del kW en horario caro -----------------------------------------------------


@pytest.mark.parametrize(
    ("mes", "expected"),
    [
        ("2026-04", 69.45),  # (6,06 × 3,45 + 37,945) × 1,18
        ("2026-05", 71.02),
        ("2026-06", 71.17),
        ("2026-07", 71.29),
        ("2026-08", 68.88),
        ("2026-09", 68.02),
    ],
)
def test_peak_kw_value_per_month(mes: str, expected: float) -> None:
    """D§5: entre S/ 68,02 y S/ 71,29."""
    assert peak_kw_value(BILLS[mes], TC) == pytest.approx(expected, abs=0.01)


@pytest.mark.parametrize(
    ("concepto", "expected"),
    [
        ("Potencia HP", True),
        ("POTENCIA EN HORA PUNTA", True),
        ("Potencia Horas Punta", True),
        ("Potencia HFP", False),
        ("Potencia Horas Fuera de Punta", False),
        ("Energía Horas Punta (HP)", False),
        ("VAD - Horas Punta", False),
    ],
)
def test_peak_capacity_charge_words(concepto: str, expected: bool) -> None:
    assert is_peak_capacity_charge(concepto) is expected


@pytest.mark.parametrize(
    ("concepto", "expected"),
    [
        ("Peaje Principal", True),
        ("PEAJE POR CONEXIÓN AL SISTEMA PRINCIPAL", True),
        ("Peaje Secundario", False),
        ("Principal", False),
    ],
)
def test_main_toll_charge_words(concepto: str, expected: bool) -> None:
    assert is_main_toll_charge(concepto) is expected


def _without(bill: BillData, concepto: str) -> BillData:
    return bill.model_copy(update={"cargos": [c for c in bill.cargos if c.concepto != concepto]})


def test_peak_kw_value_is_none_without_toll() -> None:
    assert peak_kw_value(_without(BILLS["2026-04"], "Peaje Principal"), TC) is None


def test_peak_kw_value_is_none_with_two_capacity_charges() -> None:
    bill = BILLS["2026-04"]
    capacity = next(c for c in bill.cargos if c.concepto == "Potencia HP")
    twice = bill.model_copy(update={"cargos": [*bill.cargos, capacity]})
    assert peak_kw_value(twice, TC) is None


def test_peak_kw_value_is_none_without_unit_price() -> None:
    bill = BILLS["2026-04"]
    cargos = [
        c.model_copy(update={"precio_unitario": None}) if c.concepto == "Potencia HP" else c
        for c in bill.cargos
    ]
    assert peak_kw_value(bill.model_copy(update={"cargos": cargos}), TC) is None


# --- Modelo ---------------------------------------------------------------------------


def test_bill_month_must_be_yyyy_mm() -> None:
    with pytest.raises(ValidationError):
        BillData(mes="abril", cargos=[], total_usd=0, total_pen=0)


def test_coincident_demand_time_is_parsed() -> None:
    assert str(BILLS["2026-04"].demanda_coincidente_ts) == "2026-04-14 19:00:00"
