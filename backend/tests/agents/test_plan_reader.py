"""B8b: lector de plano con respuestas grabadas (sin IA)."""

import io

import pytest
from PIL import Image, ImageDraw

from app.services.agents.llm import LLMInvalidOutputError, LLMResult, Message, TokenUsage
from app.services.agents.plan_reader import (
    MSG_NO_GENERAL,
    READER_PROMPT,
    SHEETS_PROMPT,
    STEP_DIAGRAM,
    STEP_SHEETS,
    PlanReaderError,
    load_prompt,
    read_plan,
    render_files,
)
from app.services.agents.plan_readout import ElementsReadout, SheetRead, SheetsReadout
from app.services.plan.models import Magnitude, PlanElementRead, PlanFigure, ReadType
from tests.agents.fakes import FakeClient, drawing_pdf

# Un plano de dos láminas: 1 = leyenda (sin tinta en casi todo), 2 = unifilar general.
FILES = [
    ("A-leyenda.pdf", drawing_pdf([(2000, 1500, False)])),
    ("B-unifilar.pdf", drawing_pdf([(2000, 1500, True)])),
]


def sheets_reply(general: int = 2, other: set[int] | None = None) -> SheetsReadout:
    return SheetsReadout(
        laminas=[
            SheetRead(
                numero=n,
                codigo=f"E-0{n}",
                titulo="Leyenda" if n != general else "Diagrama unifilar general",
                es_unifilar_general=n == general,
                otra_obra=n in (other or set()),
            )
            for n in (1, 2)
        ]
    )


def element(
    codigo: str | None,
    nombre: str,
    tipo: ReadType,
    padre: str | None,
    *figures: tuple[Magnitude, float, int | None],
    lamina: str = "E-02",
) -> PlanElementRead:
    return PlanElementRead(
        codigo=codigo,
        nombre_plano=nombre,
        nombre=nombre,
        tipo=tipo,
        padre=padre,
        cifras=[PlanFigure(magnitud=m, valor=v, cantidad=c, donde="tabla") for m, v, c in figures],
        lamina=lamina,
    )


def elements_reply(**changes: str) -> ElementsReadout:
    return ElementsReadout(
        elementos=[
            element(
                "T-1", "Transformador 1", ReadType.TRANSFORMER, None, (Magnitude.KVA, 500, None)
            ),
            element(
                "TG-A",
                "Tablero general A",
                ReadType.BOARD,
                changes.get("padre", "T-1"),
                (Magnitude.MAX_DEMAND_KW, 300, None),
            ),
            element(
                None,
                "Banco de condensadores",
                ReadType.CAPACITOR_BANK,
                "TG-A",
                (Magnitude.KVAR, 50, None),
                (Magnitude.STEP_KVAR, 10, 4),
            ),
            element(
                "TD-B2",
                "TD-B2",
                ReadType.BOARD,
                "TG-A",
                (Magnitude.POWER_KW, 12.5, None),
                lamina=changes.get("lamina", "E-02"),
            ),
        ]
    )


# --- Flujo normal -----------------------------------------------------------------------


def test_two_steps_send_the_right_images_and_prompts() -> None:
    client = FakeClient(sheets_reply(), elements_reply())
    reading = read_plan(FILES, client)

    first, second = client.requests
    assert first["system"] == load_prompt(SHEETS_PROMPT)
    assert first["response_model"] is SheetsReadout
    assert len(first["images"]) == 2  # la vista general de cada lámina
    assert "A-leyenda.pdf" in first["messages"][0].text
    assert second["system"] == load_prompt(READER_PROMPT)
    assert second["response_model"] is ElementsReadout
    # Solo la lámina de unifilar general: su vista general y sus 4 recortes.
    assert len(second["images"]) == 1 + 4
    text = second["messages"][0].text
    assert "«E-02»" in text and "recorte f2-c2" in text and "E-01" not in text
    assert all(r["detailed_images"] for r in client.requests)

    assert reading.read_sheets == ["B-unifilar.pdf"]
    assert [s.archivo for s in reading.readout.laminas] == ["A-leyenda.pdf", "B-unifilar.pdf"]
    assert len(reading.readout.elementos) == 4
    assert [(a.step, a.number, a.problems) for a in reading.attempts] == [
        (STEP_SHEETS, 1, []),
        (STEP_DIAGRAM, 1, []),
    ]
    assert reading.usage.input_tokens == 100_000
    assert reading.usage.cost_usd == pytest.approx(0.10)


def test_sheet_of_another_work_is_not_read() -> None:
    client = FakeClient(sheets_reply(general=2, other={2}))
    with pytest.raises(PlanReaderError) as error:
        read_plan(FILES, client)
    assert error.value.message == MSG_NO_GENERAL
    assert len(client.requests) == 1  # no se gasta el paso 2


# --- Reintentos -------------------------------------------------------------------------


def test_bad_sheet_numbers_are_retried() -> None:
    wrong = sheets_reply()
    wrong.laminas[1].numero = 1
    client = FakeClient(wrong, sheets_reply(), elements_reply())
    reading = read_plan(FILES, client)
    retry = client.requests[1]["messages"]
    assert [m.role for m in retry] == ["user", "assistant", "user"]
    assert "numeradas del 1 al 2" in retry[-1].text
    assert [len(a.problems) for a in reading.attempts] == [1, 0, 0]


def test_incoherent_diagram_is_retried_once_then_fails() -> None:
    bad = elements_reply(padre="T-9")
    client = FakeClient(sheets_reply(), bad, bad)
    with pytest.raises(PlanReaderError) as error:
        read_plan(FILES, client)
    assert "paso «diagrama»" in error.value.message and "T-9" in error.value.message
    assert "T-9" in client.requests[2]["messages"][-1].text
    assert [a.step for a in error.value.attempts] == [STEP_SHEETS, STEP_DIAGRAM, STEP_DIAGRAM]
    assert error.value.last_output == bad  # para revisarla a mano


def test_failed_diagram_keeps_the_sheets_of_step_1() -> None:
    bad = elements_reply(padre="T-9")
    client = FakeClient(sheets_reply(), bad, bad)
    with pytest.raises(PlanReaderError) as error:
        read_plan(FILES, client)
    assert error.value.sheets is not None
    assert [(s.archivo, s.codigo) for s in error.value.sheets] == [
        ("A-leyenda.pdf", "E-01"),
        ("B-unifilar.pdf", "E-02"),
    ]


def test_two_unnamed_banks_of_different_boards_are_named_by_their_board() -> None:
    """Respuesta grabada: dos bancos sin código con el mismo nombre (D§2.1)."""
    reply = elements_reply()
    reply.elementos.append(
        element(
            "TG-B", "Tablero general B", ReadType.BOARD, "T-1", (Magnitude.MAX_DEMAND_KW, 90, None)
        )
    )
    reply.elementos.append(
        element(
            None,
            "Banco de condensadores",
            ReadType.CAPACITOR_BANK,
            "TG-B",
            (Magnitude.KVAR, 20, None),
        )
    )
    client = FakeClient(sheets_reply(), reply)
    reading = read_plan(FILES, client)
    assert len(reading.attempts) == 2  # sin reintento
    banks = [e for e in reading.readout.elementos if e.tipo == ReadType.CAPACITOR_BANK]
    assert [b.nombre_plano for b in banks] == [
        "Banco de condensadores de TG-A",
        "Banco de condensadores de TG-B",
    ]


def test_split_equal_steps_are_merged_in_the_reading() -> None:
    """Respuesta grabada: 1 escalón fijo y 3 automáticos de 10 kVAR → 4 × 10."""
    reply = elements_reply()
    bank = reply.elementos[2]
    bank.cifras = [
        PlanFigure(magnitud=Magnitude.KVAR, valor=50, donde="título"),
        PlanFigure(magnitud=Magnitude.STEP_KVAR, valor=10, cantidad=1, donde="escalón fijo"),
        PlanFigure(magnitud=Magnitude.STEP_KVAR, valor=10, cantidad=3, donde="automáticos"),
    ]
    reading = read_plan(FILES, FakeClient(sheets_reply(), reply))
    steps = [f for f in reading.readout.elementos[2].cifras if f.magnitud == Magnitude.STEP_KVAR]
    assert [(f.valor, f.cantidad, f.donde) for f in steps] == [
        (10, 4, "escalón fijo + automáticos")
    ]


def test_shared_aliases_do_not_cost_a_retry() -> None:
    """Respuesta grabada: números de circuito repetidos como alias ("C1", "1")."""
    reply = elements_reply()
    reply.elementos[1].alias = ["C-1", "1"]
    reply.elementos[3].alias = ["C1", "1", "B1.03"]
    client = FakeClient(sheets_reply(), reply)
    reading = read_plan(FILES, client)
    assert len(reading.attempts) == 2  # sin reintento
    assert reading.readout.elementos[1].alias == []
    assert reading.readout.elementos[3].alias == ["B1.03"]


def machines_with_shared_label(as_code: bool) -> ElementsReadout:
    """Dos alimentadores con la misma etiqueta de tablero ("TDF-X") que alimentan a
    dos máquinas ("Bomba 1" y "Bomba 2")."""
    reply = elements_reply()
    for number in (1, 2):
        reply.elementos.append(
            element(
                "TDF-X" if as_code else None,
                f"Bomba {number}",
                ReadType.BOARD if as_code else ReadType.EQUIPMENT,
                "TG-A",
                (Magnitude.POWER_KW, 40, None),
            )
        )
    return reply


def test_prompt_has_the_shared_label_rule() -> None:
    prompt = load_prompt(READER_PROMPT)
    assert "Etiqueta de tablero repetida" in prompt
    assert "La etiqueta repetida no es su código ni su nombre" in prompt


def test_machines_behind_a_shared_label_are_equipment() -> None:
    """Respuesta grabada que sigue la regla: cada máquina es un equipo sin código."""
    client = FakeClient(sheets_reply(), machines_with_shared_label(as_code=False))
    reading = read_plan(FILES, client)
    assert len(reading.attempts) == 2  # sin reintento
    machines = reading.readout.elementos[-2:]
    assert [(m.codigo, m.nombre_plano, m.tipo) for m in machines] == [
        (None, "Bomba 1", ReadType.EQUIPMENT),
        (None, "Bomba 2", ReadType.EQUIPMENT),
    ]


def test_shared_label_used_as_code_is_retried() -> None:
    """Si la IA usa la etiqueta repetida como código de las dos, Python lo rechaza."""
    client = FakeClient(
        sheets_reply(),
        machines_with_shared_label(as_code=True),
        machines_with_shared_label(as_code=False),
    )
    reading = read_plan(FILES, client)
    assert "«TDFX» aparece en dos elementos" in client.requests[2]["messages"][-1].text
    assert len(reading.attempts) == 3


def test_retry_asks_to_keep_printed_codes() -> None:
    client = FakeClient(sheets_reply(), elements_reply(padre="T-9"), elements_reply())
    read_plan(FILES, client)
    assert "exactamente como está impreso" in client.requests[2]["messages"][-1].text


def test_retry_fixes_the_diagram() -> None:
    client = FakeClient(sheets_reply(), elements_reply(padre="T-9"), elements_reply())
    reading = read_plan(FILES, client)
    assert reading.readout.elementos[1].padre == "T-1"
    assert len(reading.attempts) == 3


def test_element_on_a_sheet_that_is_not_read_is_a_problem() -> None:
    client = FakeClient(sheets_reply(), elements_reply(lamina="E-01"), elements_reply())
    read_plan(FILES, client)
    assert "no es una de las que se leen (E-02)" in client.requests[2]["messages"][-1].text


def test_invalid_json_is_retried() -> None:
    failed = LLMResult(
        text="{",
        usage=TokenUsage(input_tokens=10, output_tokens=5, cost_usd=0.001),
        provider="fake",
        model="modelo-falso",
        latency_ms=1.0,
        message=Message(role="assistant", text="{"),
    )
    invalid = LLMInvalidOutputError("x", details="elementos: Field required", result=failed)
    client = FakeClient(sheets_reply(), invalid, elements_reply())
    reading = read_plan(FILES, client)
    assert "no es un JSON válido" in client.requests[2]["messages"][-1].text
    assert "JSON válido" in reading.attempts[1].problems[0]


# --- Archivos ---------------------------------------------------------------------------


def test_files_must_be_pdf_or_image() -> None:
    with pytest.raises(PlanReaderError, match="PDF o en imagen"):
        render_files([("plano.dwg", b"x")])
    with pytest.raises(PlanReaderError, match="No hay archivos"):
        render_files([])
    with pytest.raises(PlanReaderError, match="no es un PDF válido"):
        render_files([("plano.pdf", b"x")])
    with pytest.raises(PlanReaderError, match=r"plano\.png: La imagen no se puede abrir"):
        render_files([("plano.png", b"x")])


def test_image_is_one_sheet_without_pdf_text() -> None:
    """R2: el plano también puede venir en imagen; cada imagen es una lámina."""
    image = Image.new("RGB", (3000, 1500), "white")
    draw = ImageDraw.Draw(image)
    for x in range(0, 3000, 40):
        draw.line((x, 0, x, 1500), fill="black", width=2)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    pdf = drawing_pdf([(1000, 800, True)])
    sheets = render_files([("hoja1.pdf", pdf), ("hoja2.JPG", buffer.getvalue())])
    assert [s.archivo for s in sheets] == ["hoja1.pdf", "hoja2.JPG"]
    photo = sheets[1]
    assert (photo.width, photo.height) == (3000, 1500)
    assert photo.lines == [] and photo.tiles
    assert max(photo.overview_size) == 1568
