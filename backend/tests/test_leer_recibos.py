"""Script de prueba real del lector (B7), con un cliente de IA falso."""

import json
import logging
from pathlib import Path

import pytest

from app.config import Settings
from app.models.enums import ChargeCategory
from app.services.agents.bill_reader import drop_zero_charges
from app.services.billing.models import BillData
from app.services.billing.processed import load_bills, save_bills
from scripts import leer_recibos
from scripts.leer_recibos import ABSENT, PRESENT, DiffRow, compare_bills
from tests.agents.test_bill_reader import FakeClient, bad_sections, blank_pdf
from tests.billing.reference import reference_bills

SEDE = "sede_prueba"


def source(bills: list[BillData]) -> dict[str, BillData]:
    return {bill.mes: bill for bill in bills}


def change_charge(bill: BillData, index: int, **update: object) -> BillData:
    charges = [c.model_copy() for c in bill.cargos]
    charges[index] = charges[index].model_copy(update=update)
    return bill.model_copy(update={"cargos": charges})


# --- Comparación ------------------------------------------------------------------------


def test_identical_bills_have_no_differences() -> None:
    bills = reference_bills()
    assert compare_bills(bills, [source(bills), source(bills)]) == []


def test_changed_bill_field_is_reported() -> None:
    bills = reference_bills()
    changed = [bills[0].model_copy(update={"total_usd": 1.0}), *bills[1:]]
    rows = compare_bills(changed, [source(bills)])
    assert [(r.mes, r.campo, r.lector, r.otros) for r in rows] == [
        (bills[0].mes, "total_usd", 1.0, (bills[0].total_usd,))
    ]


def test_category_change_with_same_amount_is_reported() -> None:
    bills = reference_bills()
    original = bills[0].cargos[0]
    changed = [change_charge(bills[0], 0, categoria=ChargeCategory.OTHER), *bills[1:]]
    rows = compare_bills(changed, [source(bills)])
    assert len(rows) == 1
    assert rows[0].campo.endswith("· categoria")
    assert (rows[0].lector, rows[0].otros) == ("otros", (original.categoria.value,))


def test_igv_flag_change_with_same_amount_is_reported() -> None:
    bills = reference_bills()
    last = len(bills[0].cargos) - 1  # FISE: no lleva IGV
    changed = [change_charge(bills[0], last, lleva_igv=True), *bills[1:]]
    rows = compare_bills(changed, [source(bills)])
    assert [(r.campo.split(" · ")[1], r.lector, r.otros) for r in rows] == [
        ("lleva_igv", True, (False,))
    ]


def test_renamed_charge_is_matched_by_amount_and_its_fields_compared() -> None:
    bills = reference_bills()
    index = next(i for i, c in enumerate(bills[0].cargos) if c.concepto == "AD15")
    renamed = change_charge(
        bills[0], index, concepto="Peaje Secundario (AD15-MT)", categoria=ChargeCategory.DEMAND
    )
    rows = compare_bills([renamed, *bills[1:]], [source(bills)])
    fields = {r.campo.split(" · ")[1]: (r.lector, r.otros) for r in rows}
    assert fields == {
        "concepto": ("Peaje Secundario (AD15-MT)", ("AD15",)),
        "categoria": ("demanda", ("otros",)),
    }
    assert all(r.campo.startswith("cargo [PEN] ad15 ·") for r in rows)


def test_expected_and_blocking_differences() -> None:
    def row(campo: str, lector: object, *otros: object) -> DiffRow:
        return DiffRow("2026-01", campo, lector, otros)

    assert row("proveedor", "A S.A.", "A").expected
    assert row("cargo [PEN] x · concepto", "X largo", "X").expected
    assert row("cargo [PEN] x · cantidad", 1.0, None, None).expected
    assert row("cargo [PEN] x · precio_unitario", 2.5, None).expected
    assert row("cargo [PEN] x · unidad", "MWh", None).expected
    # Bloquean: cantidad, unidad o precio distintos de un valor que sí existe, y todo lo demás.
    assert not row("cargo [PEN] x · cantidad", 1.0, 2.0).expected
    assert not row("cargo [PEN] x · precio_unitario", 2.5, None, 3.0).expected
    assert not row("cargo [PEN] x · unidad", "MWh", "kWh").expected
    assert not row("cargo [PEN] x · monto", 1.0, 2.0).expected
    assert not row("cargo [PEN] x · categoria", "demanda", "otros").expected
    assert not row("cargo [PEN] x · lleva_igv", True, False).expected
    assert not row("cargo [PEN] x", PRESENT, ABSENT).expected
    assert not row("total_pen", 1.0, 2.0).expected
    assert not row("demanda_coincidente_ts", "a", "b").expected
    assert not row("recibo", ABSENT, PRESENT).expected


def test_missing_charge_shows_only_its_presence_row() -> None:
    bills = reference_bills()
    first = bills[0]
    # El cargo que falta no tiene par por concepto ni por monto.
    changed = [first.model_copy(update={"cargos": first.cargos[1:]}), *bills[1:]]
    rows = compare_bills(changed, [source(bills)])
    assert len(rows) == 1
    assert rows[0].campo.startswith("cargo [USD]")
    assert (rows[0].lector, rows[0].otros) == (ABSENT, (PRESENT,))


def test_missing_month_is_reported() -> None:
    bills = reference_bills()
    rows = compare_bills(bills[1:], [source(bills)])
    assert [(r.mes, r.campo, r.lector) for r in rows] == [(bills[0].mes, "recibo", ABSENT)]


# --- Programa completo (sin IA real) -----------------------------------------------------


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "crudo" / "recibos"
    folder.mkdir(parents=True)
    for bill in reference_bills():
        (folder / f"{bill.mes}.pdf").write_bytes(blank_pdf())
    save_bills(reference_bills(), tmp_path / "procesado" / SEDE)
    return tmp_path


def run(data_dir: Path, *args: str, client: FakeClient | None = None, monkeypatch=None) -> int:
    settings = Settings(_env_file=None, data_dir=data_dir)
    if client is not None:
        monkeypatch.setattr(leer_recibos, "get_llm_client", lambda *a, **k: client)
    return leer_recibos.main(["--sede", SEDE, *args], settings=settings)


def test_reading_saves_candidate_and_calls_without_touching_processed(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    processed = data_dir / "procesado" / SEDE / "recibos.json"
    before = processed.read_bytes()
    caplog.set_level(logging.INFO, logger="leer_recibos")

    client = FakeClient(*reference_bills())
    assert run(data_dir, client=client, monkeypatch=monkeypatch) == 0

    candidate_dir = data_dir / "crudo" / "lector_recibos" / SEDE
    assert load_bills(candidate_dir) == [drop_zero_charges(b) for b in reference_bills()]
    calls = json.loads((candidate_dir / "llamadas.json").read_text(encoding="utf-8"))
    assert len(calls) == 6
    assert calls[0]["error"] is None
    assert calls[0]["intentos"] == [
        {
            "intento": 1,
            "tokens_entrada": 1200,
            "tokens_salida": 800,
            "tokens_razonamiento": 0,
            "costo_usd": 0.0024,
            "ms": 12,
            "no_cuadro": [],
        }
    ]
    assert all(c["valido"] and c["revision_lectura"] == [] for c in calls)
    # Aviso de cantidad × precio: solo julio a septiembre (ver test_bill_reader).
    warned = [c["mes"] for c in calls if c["cantidad_por_precio"]]
    assert warned == ["2026-07", "2026-08", "2026-09"]
    assert processed.read_bytes() == before  # el provisional no se toca
    assert "Diferencias que bloquean: 0" in caplog.text
    assert "Criterio B7: CUMPLE" in caplog.text
    # La regla de cargos en 0 se aplica también a las fuentes, y se informa.
    assert "Referencia 2026-06: VAD - Horas Fuera de Punta" in caplog.text
    assert "Costo total estimado: USD 0.014400" in caplog.text


def test_retry_and_failed_bill_are_recorded_and_failed_bill_is_not_saved(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    bills = reference_bills()
    caplog.set_level(logging.INFO, logger="leer_recibos")
    # Abril: falla y acierta en el reintento. Mayo: falla dos veces. El resto, bien.
    client = FakeClient(bad_sections(), bills[0], bad_sections(), bad_sections(), *bills[2:])
    assert run(data_dir, client=client, monkeypatch=monkeypatch) == 0

    candidate_dir = data_dir / "crudo" / "lector_recibos" / SEDE
    saved = load_bills(candidate_dir)
    assert [b.mes for b in saved] == [b.mes for b in bills if b.mes != "2026-05"]

    raw = (candidate_dir / "llamadas.json").read_text(encoding="utf-8")
    calls = {c["archivo"]: c for c in json.loads(raw)}
    april, may = calls["2026-04.pdf"], calls["2026-05.pdf"]
    assert april["error"] is None
    assert [len(i["no_cuadro"]) > 0 for i in april["intentos"]] == [True, False]
    assert may["mes"] is None and "después de 2 intentos" in may["error"]
    assert len(may["intentos"]) == 2
    assert all(i["costo_usd"] == pytest.approx(0.0024) for i in may["intentos"])

    assert "Recibos que no se pudieron leer (no se guardan): 1" in caplog.text
    assert "| 2026-05 | recibo | — |" in caplog.text
    assert "Criterio B7: NO CUMPLE" in caplog.text
    # 8 llamadas (2 de abril, 2 de mayo y 4 del resto), todas registradas, también
    # las del recibo que falló.
    assert "Costo total estimado: USD 0.019200" in caplog.text


def reader_like(bill: BillData) -> BillData:
    """Como lo guarda el lector: concepto con el texto del recibo y cantidad,
    unidad y precio impresos donde la referencia tiene null."""
    charges = [
        c.model_copy(
            update={
                "concepto": f"Cargo por {c.concepto}",
                "cantidad": 1.0 if c.cantidad is None else c.cantidad,
                "unidad": "-" if c.unidad is None else c.unidad,
                "precio_unitario": c.monto if c.precio_unitario is None else c.precio_unitario,
            }
        )
        for c in bill.cargos
    ]
    return bill.model_copy(update={"cargos": charges, "proveedor": "Proveedor S.A."})


def test_criterion_uses_only_the_reference_and_processed_file_is_informative(
    data_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """data/procesado/<sede>/recibos.json ya es la salida de una lectura anterior:
    sus datos impresos no deben volver "bloqueantes" las diferencias esperadas."""
    previous = [reader_like(drop_zero_charges(b)) for b in reference_bills()]
    save_bills(previous, data_dir / "procesado" / SEDE)
    candidate_dir = data_dir / "crudo" / "lector_recibos" / SEDE
    caplog.set_level(logging.INFO, logger="leer_recibos")

    # El nuevo candidato lee lo mismo que la lectura anterior.
    save_bills(previous, candidate_dir)
    assert run(data_dir, "--solo-comparar") == 0
    assert "Comparación con Referencia (criterio B7):" in caplog.text
    assert "Diferencias que bloquean: 0" in caplog.text
    assert "(no cuenta para el criterio): 0 diferencia(s)" in caplog.text
    assert "Criterio B7: CUMPLE" in caplog.text

    # Un candidato igual a la referencia también cumple; las diferencias con el
    # archivo procesado solo se informan.
    caplog.clear()
    save_bills([drop_zero_charges(b) for b in reference_bills()], candidate_dir)
    assert run(data_dir, "--solo-comparar") == 0
    assert "Diferencias que bloquean: 0" in caplog.text
    assert "(no cuenta para el criterio): 0 diferencia(s)" not in caplog.text
    assert "| Mes | Campo | Lector | Procesado |" in caplog.text
    assert "Criterio B7: CUMPLE" in caplog.text


def test_compare_only_and_replace_do_not_call_the_ai(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    changed = reference_bills()
    changed[0] = changed[0].model_copy(update={"total_usd": 1.0})
    save_bills(changed, data_dir / "crudo" / "lector_recibos" / SEDE)
    caplog.set_level(logging.INFO, logger="leer_recibos")
    # Cliente sin respuestas: si se llamara a la IA, fallaría.
    monkeypatch.setattr(leer_recibos, "get_llm_client", lambda *a, **k: FakeClient())

    assert run(data_dir, "--solo-comparar") == 0
    assert "| total_usd | 1.0 |" in caplog.text
    assert "total_soles (2 decimales)" in caplog.text
    assert "Criterio B7: NO CUMPLE" in caplog.text

    assert run(data_dir, "--reemplazar") == 0
    assert load_bills(data_dir / "procesado" / SEDE) == changed


def test_compare_only_without_candidate_fails(data_dir: Path) -> None:
    assert run(data_dir, "--solo-comparar") == 1
