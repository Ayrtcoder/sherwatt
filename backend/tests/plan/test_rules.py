"""B8: validación de la lectura del plano y reglas de Python (D§2.1)."""

import pytest

from app.models.enums import EquipmentCertainty
from app.services.plan.models import (
    Magnitude,
    PlanElementRead,
    PlanFigure,
    PlanReadout,
    PlanSheet,
    ReadType,
)
from app.services.plan.processed import build_plan
from app.services.plan.rules import (
    PlanReadoutError,
    bank_capacity,
    compute_elements,
    drop_shared_aliases,
    merge_equal_steps,
    name_unnamed_duplicates,
    normalize,
    prepare_readout,
    validate_readout,
)
from tests.plan.reference import reference_plan, reference_readout, salaverry_meters

CONFIRMED = EquipmentCertainty.CONFIRMED
TO_CONFIRM = EquipmentCertainty.TO_CONFIRM


def sheet(code: str = "H-1") -> PlanSheet:
    return PlanSheet(
        archivo="hoja1", codigo=code, titulo="Unifilar", es_unifilar_general=True, otra_obra=False
    )


def element(
    name: str,
    tipo: ReadType = ReadType.BOARD,
    padre: str | None = None,
    figures: list[tuple[Magnitude, float] | tuple[Magnitude, float, int]] | None = None,
    **extra: object,
) -> PlanElementRead:
    cifras = [
        PlanFigure(magnitud=f[0], valor=f[1], cantidad=f[2] if len(f) > 2 else None, donde="x")
        for f in figures or []
    ]
    return PlanElementRead(
        codigo=extra.pop("codigo", name),  # type: ignore[arg-type]
        nombre_plano=extra.pop("nombre_plano", name),  # type: ignore[arg-type]
        nombre=name,
        tipo=tipo,
        padre=padre,
        cifras=cifras,
        lamina="H-1",
        **extra,  # type: ignore[arg-type]
    )


def readout(*elements: PlanElementRead) -> PlanReadout:
    return PlanReadout(laminas=[sheet()], elementos=list(elements))


def by_code(read: PlanReadout) -> dict:
    return {e.codigo: e for e in compute_elements(read)}


# --- Referencia de Salaverry (plano_referencia.json) --------------------------------------


def test_reference_is_coherent() -> None:
    assert validate_readout(reference_readout()) == []


def test_reference_has_transformers_and_general_boards() -> None:
    """CA3.1: TR-1 (630 kVA), TR-2 (1 250 kVA), TG-TR1, TG-TR2 y TGE-TR1."""
    elements = by_code(reference_readout())
    assert elements["TR-1"].capacidad_kva == 630
    assert elements["TR-2"].capacidad_kva == 1250
    for code in ("TG-TR1", "TG-TR2", "TGE-TR1"):
        assert elements[code].tipo == ReadType.BOARD


def test_reference_bank_capacity_uses_the_lowest_figure() -> None:
    """D§6: suma de escalones; si las cifras no coinciden, la menor."""
    elements = by_code(reference_readout())
    assert elements["BC-TG-TR2"].capacidad_kvar == 129
    assert elements["BC-TG-TR1"].capacidad_kvar == 60
    assert elements["BC-TG-TR2"].certeza == TO_CONFIRM
    assert elements["BC-TG-TR1"].certeza == TO_CONFIRM


def test_reference_keeps_every_bank_figure() -> None:
    [bank] = [
        e
        for e in reference_readout().elementos
        if e.nombre_plano.endswith("TG-TR2") and e.tipo == ReadType.CAPACITOR_BANK
    ]
    capacity = bank_capacity(bank)
    assert capacity is not None
    assert sorted(f.valor for f in capacity.figures) == [25.8, 216, 220.8]
    assert capacity.steps_kvar == 129
    assert capacity.conflicting


def test_reference_design_power_and_certainty() -> None:
    elements = by_code(reference_readout())
    assert elements["TG-TR2"].potencia_diseno_kw == 1005.47  # máxima demanda
    assert elements["SUBTD-TG-TR2"].potencia_diseno_kw == 81.6  # suma de sus hijos
    assert elements["TTA-TR1"].potencia_diseno_kw is None
    assert elements["TTA-TR1"].certeza == CONFIRMED
    for code in ("TG-TR1", "TG-TR2", "TGE-TR1", "SUBTD-TG-TR2"):
        assert elements[code].certeza == TO_CONFIRM, code
    assert elements["Chiller 1"].certeza == CONFIRMED
    assert "827.43" in " ".join(elements["TG-TR2"].motivos)


# --- Validación ---------------------------------------------------------------------------


def test_duplicate_identifier_is_rejected() -> None:
    problems = validate_readout(readout(element("A"), element("B", alias=["a"])))
    assert any("aparece en dos elementos" in p for p in problems)


def bank(padre: str, codigo: str | None = None, alias: list[str] | None = None) -> PlanElementRead:
    return element(
        "Banco",
        ReadType.CAPACITOR_BANK,
        padre=padre,
        figures=[(Magnitude.KVAR, 50)],
        codigo=codigo,
        nombre_plano="BANCO DE CONDENSADORES",
        alias=alias or [],
    )


def test_unnamed_duplicates_with_different_parents_get_their_parent() -> None:
    read = readout(
        element("TG-A"),
        element("TG-B"),
        bank("TG-A", alias=["Banco de condensadores", "B-9"]),
        bank("TG-B"),
    )
    assert validate_readout(read)  # tal como lo leyó la IA, falla
    named = name_unnamed_duplicates(read)
    assert [e.nombre_plano for e in named.elementos[2:]] == [
        "BANCO DE CONDENSADORES de TG-A",
        "BANCO DE CONDENSADORES de TG-B",
    ]
    assert named.elementos[2].alias == ["B-9"]  # el alias igual al nombre se quita
    assert validate_readout(named) == []
    assert {"BC-TG-A", "BC-TG-B"} <= set(by_code(named))
    assert name_unnamed_duplicates(named) == named  # aplicarla dos veces no cambia nada


@pytest.mark.parametrize(
    "banks",
    [
        [bank("TG-A"), bank("TG-A")],  # mismo padre
        [bank("TG-A", codigo="BC-1"), bank("TG-B", codigo="BC-1")],  # código repetido
        [bank("TG-A", codigo="BC-1"), bank("TG-B")],  # uno tiene código
    ],
)
def test_other_duplicates_still_fail(banks: list[PlanElementRead]) -> None:
    read = readout(element("TG-A"), element("TG-B"), *banks)
    assert name_unnamed_duplicates(read) == read
    assert any("aparece en dos elementos" in p for p in validate_readout(read))


def test_shared_aliases_are_dropped_but_codes_and_names_are_not() -> None:
    read = readout(
        element("TG-A", alias=["N1", "C-1"]),
        element("TG-B", alias=["N 1", "B-7"]),  # "N1" repetido en otro alias
        element("TD-C", alias=["c1", "TG-A"]),  # "C1" repetido; "TG-A" es el código de otro
    )
    assert validate_readout(read)
    cleaned = drop_shared_aliases(read)
    assert [e.alias for e in cleaned.elementos] == [[], ["B-7"], []]
    assert [e.codigo for e in cleaned.elementos] == ["TG-A", "TG-B", "TD-C"]
    assert validate_readout(cleaned) == []
    assert drop_shared_aliases(cleaned) == cleaned


def test_repeated_code_still_fails_after_preparing() -> None:
    read = readout(element("TG-A"), element("Otro", codigo="TG-A"))
    assert any("aparece en dos elementos" in p for p in validate_readout(prepare_readout(read)))


def test_equal_steps_are_merged_and_different_ones_are_not() -> None:
    read = readout(
        element(
            "B",
            ReadType.CAPACITOR_BANK,
            figures=[
                (Magnitude.KVAR, 70),
                (Magnitude.STEP_KVAR, 10, 1),
                (Magnitude.STEP_KVAR, 20, 1),
                (Magnitude.STEP_KVAR, 10, 4),
            ],
        )
    )
    read.elementos[0].cifras[1].donde = "escalón fijo"
    merged = merge_equal_steps(read)
    figures = [(f.magnitud, f.valor, f.cantidad, f.donde) for f in merged.elementos[0].cifras]
    assert figures == [
        (Magnitude.KVAR, 70, None, "x"),
        (Magnitude.STEP_KVAR, 10, 5, "escalón fijo + x"),
        (Magnitude.STEP_KVAR, 20, 1, "x"),
    ]
    assert merge_equal_steps(merged) == merged  # aplicarla dos veces no cambia nada
    before, after = bank_capacity(read.elementos[0]), bank_capacity(merged.elementos[0])
    assert before is not None and after is not None
    assert (after.kvar, after.steps_kvar) == (before.kvar, before.steps_kvar) == (70, 70)


def test_build_plan_merges_split_steps_like_the_reference() -> None:
    """1 × 25,8 + 4 × 25,8 se guarda igual que 5 × 25,8 (la referencia)."""
    read = reference_readout()
    [bank_read] = [
        e
        for e in read.elementos
        if e.tipo == ReadType.CAPACITOR_BANK and any(f.cantidad == 5 for f in e.cifras)
    ]
    step = next(f for f in bank_read.cifras if f.cantidad == 5)
    bank_read.cifras.remove(step)
    bank_read.cifras += [
        step.model_copy(update={"cantidad": 1}),
        step.model_copy(update={"cantidad": 4}),
    ]
    plan = build_plan(read, salaverry_meters())
    assert plan == reference_plan()


def test_unknown_parent_is_rejected() -> None:
    problems = validate_readout(readout(element("A", padre="X")))
    assert any("no está en el plano leído" in p for p in problems)


def test_cycle_is_rejected() -> None:
    problems = validate_readout(readout(element("A", padre="B"), element("B", padre="A")))
    assert any("ciclo" in p for p in problems)


def test_non_positive_and_bad_quantity_are_rejected() -> None:
    bad = element(
        "BC", ReadType.CAPACITOR_BANK, figures=[(Magnitude.KVAR, 0), (Magnitude.STEP_KVAR, 10)]
    )
    problems = validate_readout(readout(bad))
    assert any("no es mayor que 0" in p for p in problems)
    assert any("cantidad mal puesta" in p for p in problems)


def test_magnitude_in_wrong_type_is_rejected() -> None:
    problems = validate_readout(readout(element("A", figures=[(Magnitude.KVAR, 10)])))
    assert any("no puede tener" in p for p in problems)


def test_unknown_sheet_is_rejected() -> None:
    read = readout(element("A"))
    read.elementos[0].lamina = "Z-9"
    assert any("Z-9" in p for p in validate_readout(read))


def test_compute_raises_with_problems() -> None:
    with pytest.raises(PlanReadoutError) as error:
        compute_elements(readout(element("A", padre="X")))
    assert error.value.problems


# --- Reglas -------------------------------------------------------------------------------


def test_bank_without_steps_uses_its_title() -> None:
    bank = element("BC", ReadType.CAPACITOR_BANK, figures=[(Magnitude.KVAR, 50)])
    capacity = bank_capacity(bank)
    assert capacity is not None
    assert (capacity.kvar, capacity.conflicting) == (50, False)


def test_bank_without_figures_has_no_capacity() -> None:
    assert bank_capacity(element("BC", ReadType.CAPACITOR_BANK)) is None


def test_bank_without_code_gets_one_from_its_parent() -> None:
    read = readout(
        element("T1"),
        element(
            "Banco",
            ReadType.CAPACITOR_BANK,
            padre="T1",
            codigo=None,
            figures=[(Magnitude.STEP_KVAR, 10, 2)],
        ),
    )
    elements = by_code(read)
    assert elements["BC-T1"].capacidad_kvar == 20
    assert elements["BC-T1"].certeza == CONFIRMED


def test_feeder_power_does_not_go_through_boards_with_their_own_load() -> None:
    read = readout(
        element("G", figures=[(Magnitude.INSTALLED_KW, 30)]),
        element("P", padre="G"),  # sin cifras: suma de sus hijos
        element("H", padre="P", figures=[(Magnitude.MAX_DEMAND_KW, 50)]),
        element("E", tipo=ReadType.EQUIPMENT, padre="G", figures=[(Magnitude.POWER_KW, 30)]),
    )
    elements = by_code(read)
    assert elements["P"].potencia_diseno_kw is None
    assert elements["G"].potencia_diseno_kw == 30
    assert elements["G"].certeza == CONFIRMED  # 30 = 30 (P no suma)


def test_installed_load_different_from_feeders_is_to_confirm() -> None:
    read = readout(
        element("G", figures=[(Magnitude.INSTALLED_KW, 31)]),
        element("E", tipo=ReadType.EQUIPMENT, padre="G", figures=[(Magnitude.POWER_KW, 30)]),
    )
    assert by_code(read)["G"].certeza == TO_CONFIRM


def test_illegible_element_is_to_confirm() -> None:
    assert by_code(readout(element("A", legible=False)))["A"].certeza == TO_CONFIRM


def test_transformer_with_two_ratings_uses_the_lowest() -> None:
    read = readout(
        element("T", ReadType.TRANSFORMER, figures=[(Magnitude.KVA, 400), (Magnitude.KVA, 80)])
    )
    result = by_code(read)["T"]
    assert (result.capacidad_kva, result.certeza) == (80, TO_CONFIRM)


def test_normalize_removes_case_accents_and_signs() -> None:
    assert normalize("TF-UMAS 1") == normalize("tf-umas1") == "TFUMAS1"
    assert normalize("Celda N.º 1") == "CELDANO1"
