"""B8a: script leer_plano con el respaldo desde la referencia (sin IA)."""

import shutil
from pathlib import Path

import pytest

from app.config import Settings
from app.services.areas import AreaName
from app.services.plan.models import Magnitude
from app.services.plan.processed import PLAN_FILE, load_plan
from scripts import leer_plano
from scripts.leer_plano import ABSENT, PRESENT, compare_areas, compare_plans
from tests.plan.reference import PROCESSED_DIR, reference_plan

SEDE = "sede_prueba"


def test_identical_plans_have_no_differences() -> None:
    assert compare_plans(reference_plan(), reference_plan()) == []


def test_changed_figure_blocks() -> None:
    candidate = reference_plan()
    bank = next(
        e
        for e in candidate.lectura.elementos
        if e.cifras and e.cifras[0].magnitud == Magnitude.KVAR
    )
    bank.cifras[0].valor += 1
    rows = compare_plans(candidate, reference_plan())
    assert [r.campo for r in rows] == ["cifras"]
    assert not rows[0].expected


def test_changed_name_is_expected() -> None:
    candidate = reference_plan()
    candidate.elementos[0] = candidate.elementos[0].model_copy(update={"nombre": "Otro"})
    [row] = compare_plans(candidate, reference_plan())
    assert (row.campo, row.expected) == ("nombre", True)


def test_missing_element_and_sheet_are_reported() -> None:
    candidate = reference_plan()
    candidate.lectura.elementos.pop()
    candidate.elementos.pop()
    candidate.lectura.laminas.pop()
    rows = compare_plans(candidate, reference_plan())
    assert {(r.campo, r.candidato, r.referencia) for r in rows} == {
        ("lámina", ABSENT, PRESENT),
        ("elemento", ABSENT, PRESENT),
    }


def test_area_changes_are_listed() -> None:
    current = {"M": AreaName(medidor="M", tablero="T", area="Tienda")}
    rows = compare_areas([AreaName(medidor="M", tablero="T", area="Sala de ventas")], current)
    assert [(r.campo, r.candidato, r.referencia) for r in rows] == [
        ("area", "Sala de ventas", "Tienda")
    ]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    shutil.copytree(PROCESSED_DIR, tmp_path / "procesado" / SEDE)
    (tmp_path / "procesado" / SEDE / PLAN_FILE).unlink(missing_ok=True)
    return Settings(_env_file=None, data_dir=tmp_path)


def test_from_reference_saves_a_candidate_and_complies(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="leer_plano")
    assert leer_plano.main(["--sede", SEDE, "--desde-referencia"], settings=settings) == 0
    candidate_dir = settings.data_dir / "crudo" / "lector_plano" / SEDE / "referencia"
    assert load_plan(candidate_dir) == reference_plan()
    assert (candidate_dir / "areas.json").exists()
    assert "Criterio B8: CUMPLE" in caplog.text
    # No toca los datos procesados sin --reemplazar.
    assert load_plan(settings.data_dir / "procesado" / SEDE) is None


def test_replace_copies_only_the_plan(settings: Settings) -> None:
    leer_plano.main(["--sede", SEDE, "--desde-referencia"], settings=settings)
    processed = settings.data_dir / "procesado" / SEDE
    areas_before = (processed / "areas.json").read_bytes()
    assert leer_plano.main(["--sede", SEDE, "--reemplazar"], settings=settings) == 0
    assert load_plan(processed) == reference_plan()
    assert (processed / "areas.json").read_bytes() == areas_before


def test_compare_and_replace_without_candidate_fail(settings: Settings) -> None:
    for mode in ("--solo-comparar", "--reemplazar", "--reemplazar-areas"):
        assert leer_plano.main(["--sede", SEDE, mode, "--origen", "otro"], settings=settings) == 1


def test_compare_only_uses_the_saved_candidate(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    leer_plano.main(["--sede", SEDE, "--desde-referencia"], settings=settings)
    caplog.clear()
    caplog.set_level("INFO", logger="leer_plano")
    assert leer_plano.main(["--sede", SEDE, "--solo-comparar"], settings=settings) == 0
    assert "Diferencias que bloquean: 0" in caplog.text


def test_folder_outside_processed_data_fails(settings: Settings) -> None:
    assert leer_plano.main(["--sede", "../x", "--desde-referencia"], settings=settings) == 1
