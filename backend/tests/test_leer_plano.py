"""B8: script leer_plano. B8a: respaldo desde la referencia. B8b: lectura con IA
(respuestas grabadas, sin llamar a la IA) y --solo-recortes."""

import json
import shutil
from pathlib import Path

import pytest

from app.config import Settings
from app.services.agents.plan_readout import ElementsReadout, SheetRead, SheetsReadout
from app.services.areas import AreaName
from app.services.plan.models import Magnitude
from app.services.plan.processed import PLAN_FILE, build_plan, load_plan
from scripts import leer_plano
from scripts.leer_plano import ABSENT, PRESENT, compare_areas, compare_plans
from tests.agents.fakes import FakeClient, drawing_pdf
from tests.plan.reference import PROCESSED_DIR, reference_plan, salaverry_meters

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


# --- B8b: reglas del comparador para la lectura con IA --------------------------------


def test_sheet_code_written_differently_does_not_block() -> None:
    """El membrete puede traer el código con prefijo: la lámina de cada elemento se
    compara por su archivo."""
    candidate = reference_plan()
    general = next(s for s in candidate.lectura.laminas if s.es_unifilar_general)
    old = general.codigo
    general.codigo = f"XX_{old}"
    for read in candidate.lectura.elementos:
        read.lamina = general.codigo
    candidate.elementos = [
        e.model_copy(update={"lamina": general.codigo}) for e in candidate.elementos
    ]
    rows = compare_plans(candidate, reference_plan())
    assert [(r.campo, r.expected) for r in rows] == [("codigo de lámina", True)]


def test_other_work_flag_blocks_only_on_general_sheets() -> None:
    candidate = reference_plan()
    other = next(s for s in candidate.lectura.laminas if s.otra_obra)
    other.otra_obra = False
    [row] = compare_plans(candidate, reference_plan())
    assert (row.campo, row.expected) == ("otra_obra", True)
    general = next(s for s in candidate.lectura.laminas if s.es_unifilar_general)
    general.otra_obra = True
    rows = compare_plans(candidate, reference_plan())
    assert [(r.campo, r.expected) for r in rows] == [("otra_obra", True), ("otra_obra", False)]


def test_code_that_only_changes_case_or_signs_does_not_block() -> None:
    candidate = reference_plan()
    index = next(i for i, e in enumerate(candidate.elementos) if e.codigo == "TD-A1")
    candidate.elementos[index] = candidate.elementos[index].model_copy(update={"codigo": "td a1"})
    [row] = compare_plans(candidate, reference_plan())
    assert (row.campo, row.expected) == ("codigo", True)
    candidate.elementos[index] = candidate.elementos[index].model_copy(update={"codigo": "TD-A9"})
    [row] = compare_plans(candidate, reference_plan())
    assert (row.campo, row.expected) == ("codigo", False)


def _swap_code(new_code: str) -> list:
    """Candidato donde un tablero usa `new_code` como código y el de la referencia
    como alias; su hijo lo cita como padre por ese código."""
    readout = reference_plan().lectura
    [board] = [e for e in readout.elementos if "TTA-TI" in e.alias]
    old = board.codigo
    board.codigo, board.alias = new_code, [old]
    for element in readout.elementos:
        if element.padre == old:
            element.padre = new_code
    candidate = build_plan(readout, salaverry_meters())
    return compare_plans(candidate, reference_plan())


def test_code_and_alias_swapped_do_not_block() -> None:
    """Los dos códigos están impresos: usar uno u otro no bloquea, ni en el padre."""
    rows = _swap_code("TTA-TI")
    assert {r.campo for r in rows} == {"codigo", "padre"}
    assert all(r.expected for r in rows)


def test_code_that_is_not_printed_for_that_element_blocks() -> None:
    rows = _swap_code("TTA-XX")
    assert {(r.campo, r.expected) for r in rows} == {("codigo", False), ("padre", False)}


# --- B8b: lectura con IA (respuestas grabadas) y --solo-recortes ------------------------


def plan_files(folder: Path) -> list[str]:
    """Un PDF chico por lámina de la referencia, con el mismo nombre de archivo."""
    folder.mkdir()
    names = sorted(s.archivo for s in reference_plan().lectura.laminas)
    for name in names:
        (folder / name).write_bytes(drawing_pdf([(900, 600, True)]))
    return names


def recorded_replies(names: list[str]) -> tuple[SheetsReadout, ElementsReadout]:
    """Lo que devolvería una IA que lee igual que la referencia."""
    readout = reference_plan().lectura
    by_file = {s.archivo: s for s in readout.laminas}
    sheets = SheetsReadout(
        laminas=[
            SheetRead(
                numero=n,
                codigo=by_file[name].codigo,
                titulo=by_file[name].titulo,
                es_unifilar_general=by_file[name].es_unifilar_general,
                otra_obra=by_file[name].otra_obra,
                nota=by_file[name].nota,
            )
            for n, name in enumerate(names, start=1)
        ]
    )
    return sheets, ElementsReadout(elementos=readout.elementos)


def test_ai_reading_saves_candidate_and_calls(
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    names = plan_files(tmp_path / "plano")
    client = FakeClient(*recorded_replies(names))
    monkeypatch.setattr(leer_plano, "get_llm_client", lambda *a, **k: client)
    caplog.set_level("INFO", logger="leer_plano")

    argv = ["--sede", SEDE, "--carpeta", str(tmp_path / "plano")]
    assert leer_plano.main(argv, settings=settings) == 0

    candidate_dir = settings.data_dir / "crudo" / "lector_plano" / SEDE / client.model
    assert compare_plans(load_plan(candidate_dir), reference_plan()) == []
    calls = json.loads((candidate_dir / "llamadas.json").read_text(encoding="utf-8"))
    assert [i["paso"] for i in calls["intentos"]] == ["láminas", "diagrama"]
    assert calls["error"] is None and calls["laminas_leidas"] == [
        "Diagrama unifilar-Layout5_BN.pdf"
    ]
    assert "Criterio B8: CUMPLE" in caplog.text
    assert load_plan(settings.data_dir / "procesado" / SEDE) is None  # sin --reemplazar


def test_failed_ai_reading_keeps_the_calls_and_last_answer(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = plan_files(tmp_path / "plano")
    sheets, elements = recorded_replies(names)
    broken = elements.model_copy(deep=True)
    broken.elementos[0].padre = "no existe"
    client = FakeClient(sheets, broken, broken)
    monkeypatch.setattr(leer_plano, "get_llm_client", lambda *a, **k: client)

    argv = ["--sede", SEDE, "--carpeta", str(tmp_path / "plano")]
    assert leer_plano.main(argv, settings=settings) == 1
    target = settings.data_dir / "crudo" / "lector_plano" / SEDE / client.model
    calls = json.loads((target / "llamadas.json").read_text(encoding="utf-8"))
    assert len(calls["intentos"]) == 3 and "no existe" in calls["error"]
    failed = json.loads((target / "lectura_fallida.json").read_text(encoding="utf-8"))
    assert len(failed["laminas"]) == len(names)  # el paso 1 sí se guarda
    assert any(s["otra_obra"] for s in failed["laminas"])
    assert failed["ultima_respuesta"]["elementos"][0]["padre"] == "no existe"
    assert not (target / PLAN_FILE).exists()


def test_only_tiles_saves_images_without_ai(
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    names = plan_files(tmp_path / "plano")

    def no_ai(*_a: object, **_k: object) -> None:
        raise AssertionError("--solo-recortes no debe crear el cliente de IA")

    monkeypatch.setattr(leer_plano, "get_llm_client", no_ai)
    caplog.set_level("INFO", logger="leer_plano")
    argv = ["--sede", SEDE, "--carpeta", str(tmp_path / "plano"), "--solo-recortes"]
    assert leer_plano.main(argv, settings=settings) == 0
    tiles = settings.data_dir / "crudo" / "lector_plano" / SEDE / "recortes"
    for name in names:
        folder = tiles / Path(name).stem
        assert (folder / "vista_general.png").exists() and (folder / "f1-c1.png").exists()
    assert "gemini-3.8-flash" in caplog.text and "claude-sonnet-5-5" in caplog.text
