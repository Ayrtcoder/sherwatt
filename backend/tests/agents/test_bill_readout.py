"""Conversión de la respuesta de la IA (BillReadout) a BillData: Python decide el IGV."""

import pytest

from app.services.agents.bill_readout import (
    BillReadout,
    ChargeRead,
    ReadoutError,
    SectionRead,
    check_sections,
    to_bill_data,
)
from app.services.billing.calculations import validate_bill
from app.services.billing.models import BillData, ChargeData
from tests.agents.test_bill_reader import readout_from_bill
from tests.billing.reference import reference_bills


def charge(concepto: str, monto: float, seccion: int) -> ChargeRead:
    return ChargeRead(
        concepto=concepto, categoria="otros", monto=monto, moneda="PEN", seccion=seccion
    )


def readout(secciones: list[SectionRead], cargos: list[ChargeRead]) -> BillReadout:
    return BillReadout(
        mes="2026-01", secciones=secciones, cargos=cargos, total_usd=0.0, total_pen=0.0
    )


def section(numero: int, igv: float | None, subtotal: float | None = None) -> SectionRead:
    return SectionRead(
        numero=numero, nombre=f"Sección {numero}", moneda="PEN", subtotal=subtotal, igv=igv
    )


# --- Esquema ------------------------------------------------------------------------------


def test_ai_does_not_decide_igv() -> None:
    assert "lleva_igv" not in ChargeRead.model_fields
    assert set(ChargeRead.model_fields) == (set(ChargeData.model_fields) - {"lleva_igv"}) | {
        "seccion",
        "unidad_precio",
    }


def test_price_unit_is_read_but_not_saved() -> None:
    assert "unidad_precio" not in ChargeData.model_fields
    data = readout([section(1, 1.8)], [charge("AD15", 289.36, 1)])
    data.cargos[0].unidad_precio = "ctm. S/./kWh"
    bill = to_bill_data(data)
    assert "unidad_precio" not in bill.cargos[0].model_dump()
    assert "ctm" not in bill.model_dump_json()


def test_readout_has_the_same_bill_fields_plus_sections() -> None:
    assert set(BillReadout.model_fields) == set(BillData.model_fields) | {"secciones"}


# --- lleva_igv = (IGV impreso de su sección > 0) ----------------------------------------------


def test_charge_in_section_without_igv_is_false_even_next_to_a_section_with_igv() -> None:
    # Como en el recibo: "Otros cargos" (FOSE) con IGV, y justo después LER (sin
    # línea de IGV) y FISE (IGV 0,00). LER queda sin IGV aunque la sección
    # vecina tenga IGV.
    data = readout(
        [section(1, 7318.93), section(2, 547.36), section(3, None), section(4, 0.0)],
        [
            charge("Peaje", 40660.74, 1),
            charge("FOSE", 3040.90, 2),
            charge("LER", 2413.17, 3),
            charge("FISE", 3180.34, 4),
        ],
    )
    bill = to_bill_data(data)
    assert [(c.concepto, c.lleva_igv) for c in bill.cargos] == [
        ("Peaje", True),
        ("FOSE", True),
        ("LER", False),
        ("FISE", False),
    ]


def test_conversion_keeps_every_other_field() -> None:
    for bill in reference_bills():
        assert to_bill_data(readout_from_bill(bill)) == bill, bill.mes


def test_reference_bills_converted_from_sections_are_valid() -> None:
    for bill in reference_bills():
        assert validate_bill(to_bill_data(readout_from_bill(bill))).valid, bill.mes


def test_charge_in_unknown_section_is_an_error() -> None:
    data = readout([section(1, 10.0)], [charge("LER", 1.0, 2)])
    with pytest.raises(ReadoutError, match="«LER» está en la sección 2"):
        to_bill_data(data)


def test_repeated_section_number_is_an_error() -> None:
    data = readout([section(1, 10.0), section(1, None)], [charge("LER", 1.0, 1)])
    with pytest.raises(ReadoutError, match="repite la sección número 1"):
        to_bill_data(data)


# --- Revisión por sección (± 0,01): solo avisa -----------------------------------------------


def test_sections_that_add_up_have_no_warnings() -> None:
    for bill in reference_bills():
        assert check_sections(readout_from_bill(bill)) == [], bill.mes


def test_section_that_does_not_add_up_warns() -> None:
    data = readout(
        [section(1, 1.8, subtotal=10.0), section(2, None, subtotal=5.0)],
        [charge("A", 6.0, 1), charge("B", 4.02, 1), charge("C", 5.0, 2)],
    )
    issues = check_sections(data)
    assert [(i.seccion, round(i.diff, 2)) for i in issues] == [("Sección 1", 0.02)]


def test_difference_of_one_cent_is_accepted_and_missing_subtotal_is_skipped() -> None:
    data = readout(
        [section(1, 1.8, subtotal=10.0), section(2, None)],
        [charge("A", 10.01, 1), charge("B", 99.0, 2)],
    )
    assert check_sections(data) == []
