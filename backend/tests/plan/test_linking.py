"""B8: unión de los elementos del plano con los medidores (R3, CA3.2, D§2.1)."""

from app.services.plan.linking import MeterRef, link_meters, match_meter
from app.services.plan.models import PlanReadout
from tests.plan.reference import reference_plan, reference_readout
from tests.plan.test_rules import element, readout

TG_TR2_METERS = {
    "Chiller 1",
    "Chiller 2",
    "TF-BAHP",
    "TF-BAHS",
    "TF-UMAS 1",
    "TF-UMAS 2",
    "TF-VM",
    "SUBTD TG-TR2 (TF-AA1)",
}


def test_tg_tr2_is_linked_to_its_eight_meters() -> None:
    """CA3.2: los 8 hijos de TG-TR2 tienen su medidor."""
    plan = reference_plan()
    children = {e.medidor for e in plan.elementos if e.padre == "TG-TR2" and e.medidor}
    assert children == TG_TR2_METERS


def test_general_boards_are_linked_to_their_general_meters() -> None:
    linked = {e.codigo: e.medidor for e in reference_plan().elementos}
    assert linked["TG-TR2"] == "TG-TR2 (TF-AA)"
    assert linked["TG-TR1"] == "Llave general TG-TR1"
    assert linked["TGE-TR1"] == "Llave General TGE-TR1"
    assert linked["TD-A3"] == "Tablero TD-A3 (Alumbrado  Tercer Piso)"


def test_meters_without_element_are_listed() -> None:
    assert reference_plan().medidores_sin_unir == ["Red de emergencia", "Red normal"]


def test_longest_match_wins() -> None:
    """ "SUBTD TG-TR2 (…)" contiene TG-TR2 y TR2, pero gana SUBTD-TG-TR2."""
    read: PlanReadout = reference_readout()
    position = match_meter("SUBTD TG-TR2 (TF-AA1)", read)
    assert position is not None
    assert read.elementos[position].codigo == "SUBTD-TG-TR2"


def test_partial_word_does_not_match() -> None:
    assert match_meter("Tablero A10", readout(element("A1"))) is None


def test_tie_between_elements_is_not_linked() -> None:
    read = readout(element("AB", codigo="AB"), element("CD", codigo="CD"))
    assert match_meter("AB CD", read) is None


def test_duplicate_meter_loses_against_the_original() -> None:
    read = readout(element("X1"))
    meters = [MeterRef("Red X1"), MeterRef("Copia X1", duplicate_of="Red X1")]
    linking = link_meters(read, meters)
    assert linking.meter_by_element == {0: "Red X1"}
    assert linking.unmatched_meters == ["Copia X1"]


def test_two_original_meters_for_one_element_are_not_linked() -> None:
    linking = link_meters(readout(element("X1")), [MeterRef("A X1"), MeterRef("B X1")])
    assert linking.meter_by_element == {}
    assert linking.unmatched_meters == ["A X1", "B X1"]
