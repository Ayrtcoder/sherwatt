"""Lector de recibos (B7) con un cliente de IA falso: no llama a la API real."""

import io
from datetime import timedelta, timezone
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pytest
from pydantic import BaseModel

from app.services.agents.bill_reader import (
    BillReaderError,
    drop_zero_charges,
    load_prompt,
    normalize_bill,
    read_bill,
    read_bills,
)
from app.services.agents.bill_readout import BillReadout, ChargeRead, SectionRead
from app.services.agents.llm import (
    LLMError,
    LLMInvalidOutputError,
    LLMResult,
    Message,
    TokenUsage,
)
from app.services.agents.pdf_pages import pdf_pages
from app.services.billing.calculations import (
    check_bill_reading,
    check_charge_products,
    validate_bill,
)
from app.services.billing.models import BillData
from tests.billing.reference import reference_bills

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def blank_pdf(pages: int = 1) -> bytes:
    """PDF con páginas en blanco (sin texto), creado en la prueba."""
    document = pdfium.PdfDocument.new()
    for _ in range(pages):
        document.new_page(200, 300)
    buffer = io.BytesIO()
    document.save(buffer)
    document.close()
    return buffer.getvalue()


def readout_from_bill(bill: BillData) -> BillReadout:
    """Lo que devolvería la IA para `bill`: los cargos con IGV de cada moneda en
    una sección con IGV, y cada cargo sin IGV en su propia sección sin línea de
    IGV (como LER y FISE en los recibos reales)."""
    sections: list[SectionRead] = []
    charges: list[ChargeRead] = []
    with_igv: dict[str, int] = {}
    for charge in bill.cargos:
        if charge.lleva_igv:
            if charge.moneda not in with_igv:
                with_igv[charge.moneda] = len(sections) + 1
                sections.append(
                    SectionRead(numero=len(sections) + 1, nombre="Con IGV", moneda=charge.moneda)
                )
            number = with_igv[charge.moneda]
        else:
            number = len(sections) + 1
            sections.append(
                SectionRead(
                    numero=number,
                    nombre=charge.concepto,
                    moneda=charge.moneda,
                    total=charge.monto,
                )
            )
        charges.append(ChargeRead(**charge.model_dump(exclude={"lleva_igv"}), seccion=number))
    for section in sections:
        if section.numero in with_igv.values():
            subtotal = round(sum(c.monto for c in charges if c.seccion == section.numero), 2)
            section.subtotal = subtotal
            section.igv = round(subtotal * 0.18, 2)
            section.total = round(subtotal + section.igv, 2)
    data = bill.model_dump(exclude={"cargos"})
    return BillReadout(**data, secciones=sections, cargos=charges)


class FakeClient:
    """Imita LLMClient: devuelve las respuestas dadas y guarda cada llamada.
    Un BillData se entrega como lo devolvería la IA (BillReadout)."""

    provider = "fake"
    model = "modelo-falso"

    def __init__(self, *replies: BaseModel | Exception | None) -> None:
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []

    def complete(
        self,
        system: str,
        messages: list[Message],
        images: list[bytes] | None = None,
        tools: Any = None,
        response_model: type[BaseModel] | None = None,
    ) -> LLMResult:
        self.requests.append(
            {
                "system": system,
                "messages": messages,
                "images": images or [],
                "response_model": response_model,
            }
        )
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, BillData):
            reply = readout_from_bill(reply)
        return LLMResult(
            text="{}",
            parsed=reply,
            usage=TokenUsage(input_tokens=1200, output_tokens=800, cost_usd=0.0024),
            provider=self.provider,
            model=self.model,
            latency_ms=12.0,
            message=Message(role="assistant"),
        )


def with_charge_change(bill: BillData, delta: float) -> BillData:
    """El mismo recibo con el primer cargo en soles cambiado en `delta`."""
    charges = [c.model_copy() for c in bill.cargos]
    index = next(i for i, c in enumerate(charges) if c.moneda == "PEN")
    charges[index] = charges[index].model_copy(update={"monto": charges[index].monto + delta})
    return bill.model_copy(update={"cargos": charges})


# --- Páginas del PDF ------------------------------------------------------------------


def test_pdf_pages_gives_text_and_png_per_page() -> None:
    pages = pdf_pages(blank_pdf(2))
    assert [p.number for p in pages] == [1, 2]
    assert all(p.text == "" for p in pages)
    assert all(p.png.startswith(PNG_SIGNATURE) for p in pages)


def test_pdf_pages_rejects_a_file_that_is_not_pdf() -> None:
    with pytest.raises(ValueError, match="no es un PDF válido"):
        pdf_pages(b"esto no es un pdf")


# --- Lectura --------------------------------------------------------------------------


def test_read_bill_sends_prompt_text_images_and_schema() -> None:
    bill = reference_bills()[0]  # abril: sin cargos en 0
    client = FakeClient(bill)
    reading = read_bill(blank_pdf(2), client, source="recibo.pdf")

    request = client.requests[0]
    assert request["system"] == load_prompt()
    assert request["response_model"] is BillReadout
    assert len(request["images"]) == 2
    assert all(img.startswith(PNG_SIGNATURE) for img in request["images"])
    # Sin texto en el PDF: se le pide leer solo las imágenes.
    assert "escaneado" in request["messages"][0].text

    assert reading.bill == bill
    assert reading.source == "recibo.pdf"
    assert reading.validation.valid
    assert reading.issues == []
    assert reading.section_issues == []
    # Tokens y costo de la llamada (NF4).
    assert reading.usage.input_tokens == 1200
    assert reading.usage.output_tokens == 800
    assert reading.usage.cost_usd == pytest.approx(0.0024)
    assert reading.model == "modelo-falso"


def test_read_bill_normalizes_what_the_ai_read() -> None:
    bill = reference_bills()[0]
    zero = bill.cargos[0].model_copy(update={"concepto": "Exceso en HP", "monto": 0.0})
    aware = bill.demanda_coincidente_ts.replace(tzinfo=timezone(timedelta(hours=-5)))
    read = bill.model_copy(update={"cargos": [*bill.cargos, zero], "demanda_coincidente_ts": aware})

    reading = read_bill(blank_pdf(), FakeClient(read))
    assert reading.bill == bill


def test_zero_charges_are_dropped() -> None:
    june = next(b for b in reference_bills() if any(c.monto == 0 for c in b.cargos))
    cleaned = drop_zero_charges(june)
    assert all(c.monto != 0 for c in cleaned.cargos)
    assert len(cleaned.cargos) == len(june.cargos) - 1
    assert validate_bill(cleaned) == validate_bill(june)


@pytest.mark.parametrize("offset", [0, -5])
def test_timestamp_keeps_printed_time_without_zone(offset: int) -> None:
    bill = reference_bills()[0]
    printed = bill.demanda_coincidente_ts
    aware = printed.replace(tzinfo=timezone(timedelta(hours=offset)))
    result = normalize_bill(bill.model_copy(update={"demanda_coincidente_ts": aware}))
    assert result.demanda_coincidente_ts == printed
    assert result.demanda_coincidente_ts.tzinfo is None


def test_prompt_forbids_calculations() -> None:
    prompt = load_prompt()
    assert "No calcules" in prompt
    assert "null" in prompt


def test_read_bill_without_bill_in_reply_is_an_error() -> None:
    with pytest.raises(BillReaderError, match="no devolvió los datos del recibo"):
        read_bill(blank_pdf(), FakeClient(None), source="x.pdf")


def test_read_bill_with_bad_pdf_is_an_error_in_spanish() -> None:
    with pytest.raises(BillReaderError, match="x.pdf: El archivo no es un PDF válido"):
        read_bill(b"nada", FakeClient(), source="x.pdf")


def test_llm_error_is_propagated_with_its_message() -> None:
    error = LLMError("Se agotó la cuota diaria de la IA; intenta mañana.")
    with pytest.raises(LLMError) as raised:
        read_bill(blank_pdf(), FakeClient(error))
    assert raised.value.message == error.message


def test_read_bills_sorts_by_month(tmp_path: Path) -> None:
    bills = reference_bills()
    paths = []
    for name in ("b.pdf", "a.pdf"):
        path = tmp_path / name
        path.write_bytes(blank_pdf())
        paths.append(path)
    readings = read_bills(paths, FakeClient(bills[1], bills[0]))
    assert [r.bill.mes for r in readings] == [bills[0].mes, bills[1].mes]
    assert [r.source for r in readings] == ["a.pdf", "b.pdf"]


def test_read_bills_rejects_two_bills_of_the_same_month(tmp_path: Path) -> None:
    bill = reference_bills()[0]
    paths = []
    for name in ("a.pdf", "b.pdf"):
        path = tmp_path / name
        path.write_bytes(blank_pdf())
        paths.append(path)
    with pytest.raises(BillReaderError, match="a.pdf y b.pdf son del mismo mes"):
        read_bills(paths, FakeClient(bill, bill))


# --- Revisión de la lectura (± 0,01) y validación R4 (± 1) ---------------------------


def test_reference_bills_pass_the_reading_check() -> None:
    for bill in reference_bills():
        assert check_bill_reading(bill) == [], bill.mes


def test_small_difference_warns_but_bill_stays_valid() -> None:
    bill = with_charge_change(reference_bills()[0], 0.05)
    issues = check_bill_reading(bill)
    assert [i.check for i in issues] == ["total_pen"]
    assert issues[0].diff == pytest.approx(0.05 * 1.18, abs=0.01)
    assert validate_bill(bill).valid


def test_large_difference_fails_both_checks() -> None:
    bill = with_charge_change(reference_bills()[0], 2.0)
    assert [i.check for i in check_bill_reading(bill)] == ["total_pen"]
    assert not validate_bill(bill).valid


def test_usd_subtotal_is_checked() -> None:
    bill = reference_bills()[0]
    bill = bill.model_copy(update={"subtotal_usd": bill.subtotal_usd + 0.5})
    assert [i.check for i in check_bill_reading(bill)] == ["subtotal_usd"]


def test_missing_subtotal_is_not_checked() -> None:
    bill = reference_bills()[0].model_copy(update={"subtotal_usd": None})
    assert check_bill_reading(bill) == []


# --- Aviso de cantidad × precio (1 % del monto, mínimo 0,01) -------------------------


def test_product_warnings_in_reference_bills() -> None:
    # Hecho de los recibos verificados a mano: de julio a septiembre, cantidad ×
    # precio unitario de las dos líneas de energía no da el monto impreso (el
    # aviso es correcto; no cambia `valido`). Abril a junio no tienen avisos.
    warned = {
        bill.mes: [i.concepto for i in check_charge_products(bill)] for bill in reference_bills()
    }
    energy = ["Energía Horas Punta (HP)", "Energía Horas Fuera de Punta (HFP)"]
    assert warned == {
        "2026-04": [],
        "2026-05": [],
        "2026-06": [],
        "2026-07": energy,
        "2026-08": energy,
        "2026-09": energy,
    }


def with_first_charge(**update: object) -> BillData:
    bill = reference_bills()[0]  # primer cargo: 48,433 MWh × 38,59 = 1 869,03
    charges = [bill.cargos[0].model_copy(update=update), *bill.cargos[1:]]
    return bill.model_copy(update={"cargos": charges})


def test_rounded_quantity_within_one_percent_is_accepted() -> None:
    assert check_charge_products(with_first_charge(cantidad=48.4)) == []  # −0,07 %


def test_product_off_by_more_than_one_percent_warns_but_keeps_valid() -> None:
    bill = with_first_charge(precio_unitario=700.9)
    issues = check_charge_products(bill)
    assert [i.concepto for i in issues] == [bill.cargos[0].concepto]
    assert issues[0].product == pytest.approx(48.433 * 700.9)
    assert validate_bill(bill).valid
    assert check_bill_reading(bill) == []


def test_product_needs_quantity_and_price() -> None:
    assert check_charge_products(with_first_charge(precio_unitario=None)) == []
    assert check_charge_products(with_first_charge(cantidad=None)) == []


def cents_bill() -> BillData:
    """Un cargo de 223 271 kWh × 0,13 ctm/kWh = S/ 290,25 (monto 289,36)."""
    bill = with_first_charge(cantidad=223271.0, unidad="kWh", precio_unitario=0.13)
    return bill.model_copy(update={"cargos": [bill.cargos[0].model_copy(update={"monto": 289.36})]})


@pytest.mark.parametrize(
    ("price_unit", "warned"),
    [("ctm. S/./kWh", False), ("CTM S//kWh", False), ("S/./kWh", True), (None, True)],
)
def test_price_unit_in_cents_divides_the_price_by_100(price_unit: str | None, warned: bool) -> None:
    # Sin dividir: 223 271 × 0,13 = 29 025,23, unas 100 veces el monto.
    issues = check_charge_products(cents_bill(), [price_unit])
    assert bool(issues) is warned


def test_quantity_unit_does_not_trigger_the_cents_rule() -> None:
    bill = cents_bill()
    bill = bill.model_copy(
        update={"cargos": [bill.cargos[0].model_copy(update={"unidad": "ctm kWh"})]}
    )
    assert len(check_charge_products(bill)) == 1


def test_read_bill_uses_the_price_unit_read_by_the_ai() -> None:
    bill = reference_bills()[0]
    index = next(i for i, c in enumerate(bill.cargos) if c.concepto == "AD15")
    ad15 = bill.cargos[index].model_copy(
        update={"cantidad": 223271.0, "unidad": "kWh", "precio_unitario": 0.13}
    )
    zero = bill.cargos[0].model_copy(
        update={"concepto": "Exceso en HP", "cantidad": 0.0, "monto": 0.0}
    )
    # El cargo en 0 va antes: la unidad de precio debe seguir alineada al quitarlo.
    charges = [zero, *bill.cargos[:index], ad15, *bill.cargos[index + 1 :]]
    readout = readout_from_bill(bill.model_copy(update={"cargos": charges}))
    readout.cargos[index + 1].unidad_precio = "ctm. S/./kWh"

    reading = read_bill(blank_pdf(), FakeClient(readout))
    assert reading.product_issues == []
    assert all(c.monto != 0 for c in reading.bill.cargos)

    readout.cargos[index + 1].unidad_precio = "S/./kWh"
    reading = read_bill(blank_pdf(), FakeClient(readout))
    assert [p.concepto for p in reading.product_issues] == ["AD15"]


def test_read_bill_with_unknown_section_is_an_error() -> None:
    readout = readout_from_bill(reference_bills()[0])
    readout.cargos[0].seccion = 99
    with pytest.raises(BillReaderError, match="x.pdf: .*sección 99"):
        read_bill(blank_pdf(), FakeClient(readout), source="x.pdf")


# --- Un reintento si las secciones o el total no cuadran (D§5) ------------------------


def bad_sections() -> BillReadout:
    """Lectura cuya sección 1 no suma su subtotal impreso."""
    readout = readout_from_bill(reference_bills()[0])
    readout.secciones[0].subtotal += 5.0
    return readout


def bad_total() -> BillReadout:
    """Lectura que pone IGV en la sección de un cargo que no lo lleva (como LER):
    los cargos en S/ ya no cuadran con el total a pagar."""
    readout = readout_from_bill(reference_bills()[0])
    no_igv = next(s for s in readout.secciones if s.igv is None)
    no_igv.igv = 1.0
    return readout


def test_failed_first_attempt_is_retried_and_the_second_is_used() -> None:
    good = reference_bills()[0]
    client = FakeClient(bad_sections(), good)
    reading = read_bill(blank_pdf(), client, source="x.pdf")

    assert reading.bill == good
    assert len(client.requests) == 2
    # El segundo pedido incluye la respuesta anterior y qué no cuadró.
    retry = client.requests[1]["messages"]
    assert [m.role for m in retry] == ["user", "assistant", "user"]
    assert "sección 1" in retry[-1].text
    assert "subtotal impreso es" in retry[-1].text
    assert "no cambies ningún monto" in retry[-1].text
    assert len(client.requests[1]["images"]) == 1
    # Cada intento queda registrado con sus tokens, su costo y qué no cuadró.
    assert [a.number for a in reading.attempts] == [1, 2]
    assert reading.attempts[0].problems and not reading.attempts[1].problems
    assert reading.usage.input_tokens == 2400
    assert reading.usage.cost_usd == pytest.approx(0.0048)


def test_total_that_does_not_add_up_is_retried() -> None:
    client = FakeClient(bad_total(), reference_bills()[0])
    reading = read_bill(blank_pdf(), client)
    assert "total a pagar en S/" in reading.attempts[0].problems[0]
    assert reading.validation.valid


def test_two_failed_attempts_are_an_error_with_both_attempts() -> None:
    client = FakeClient(bad_sections(), bad_sections())
    with pytest.raises(BillReaderError, match="x.pdf: después de 2 intentos") as raised:
        read_bill(blank_pdf(), client, source="x.pdf")
    assert len(client.requests) == 2  # nunca más de un reintento
    assert [a.number for a in raised.value.attempts] == [1, 2]
    assert all(a.problems for a in raised.value.attempts)
    assert "Revísalo a mano" in raised.value.message


def invalid_json(tokens: int = 1000) -> LLMInvalidOutputError:
    """Lo que lanza el cliente de Claude si su JSON no cumple el formato (D§7)."""
    result = LLMResult(
        text='{"mes": "2026-04"}',
        usage=TokenUsage(input_tokens=tokens, output_tokens=50, cost_usd=0.001),
        provider="claude",
        model="claude-sonnet-5-5",
        latency_ms=9.0,
        message=Message(role="assistant", text='{"mes": "2026-04"}'),
    )
    return LLMInvalidOutputError(
        "La IA devolvió una respuesta con un formato inesperado; intenta de nuevo.",
        details="cargos: Field required",
        result=result,
    )


def test_invalid_json_is_retried_and_the_second_attempt_is_used() -> None:
    good = reference_bills()[0]
    client = FakeClient(invalid_json(), good)
    reading = read_bill(blank_pdf(), client, source="x.pdf")

    assert reading.bill == good
    retry = client.requests[1]["messages"]
    assert [m.role for m in retry] == ["user", "assistant", "user"]
    assert "no es un JSON válido" in retry[-1].text
    assert "cargos: Field required" in retry[-1].text
    first = reading.attempts[0]
    assert first.usage.input_tokens == 1000  # la llamada fallida queda registrada
    assert "no es un JSON válido" in first.problems[0]
    assert reading.usage.cost_usd == pytest.approx(0.001 + 0.0024)


def test_invalid_json_twice_is_an_error_with_both_attempts() -> None:
    client = FakeClient(invalid_json(), invalid_json())
    with pytest.raises(BillReaderError, match="x.pdf: después de 2 intentos") as raised:
        read_bill(blank_pdf(), client, source="x.pdf")
    assert len(client.requests) == 2
    assert len(raised.value.attempts) == 2


def test_other_ai_errors_are_not_retried() -> None:
    client = FakeClient(LLMError("Se agotó la cuota diaria de la IA; intenta mañana."))
    with pytest.raises(LLMError):
        read_bill(blank_pdf(), client)
    assert len(client.requests) == 1


def test_good_first_attempt_is_not_retried() -> None:
    client = FakeClient(reference_bills()[0])
    reading = read_bill(blank_pdf(), client)
    assert len(client.requests) == 1
    assert len(reading.attempts) == 1


def test_read_bill_reports_product_warnings() -> None:
    bill = with_first_charge(precio_unitario=700.9)
    reading = read_bill(blank_pdf(), FakeClient(bill))
    assert len(reading.product_issues) == 1
    assert reading.validation.valid
