"""Lector de recibos (B7, D§2 paso 3, D§5, D§7).

La IA solo lee el recibo (texto + imagen de cada página) y devuelve un
`BillReadout` (con las secciones del recibo). Python lo convierte a `BillData`
(decide el IGV de cada cargo), y hace las sumas y validaciones (`billing/`).
Si las secciones o el total no cuadran, se le pide a la IA ese recibo una vez
más, diciéndole qué no cuadró; si vuelve a fallar, la lectura falla.
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path

from app.services.agents.bill_readout import (
    BillReadout,
    ReadoutError,
    SectionIssue,
    check_sections,
    to_bill_data,
)
from app.services.agents.llm import LLMClient, LLMInvalidOutputError, Message, TokenUsage
from app.services.agents.pdf_pages import pdf_pages
from app.services.billing.calculations import (
    TOLERANCE_PEN,
    TOLERANCE_USD,
    BillValidation,
    ChargeProductIssue,
    ReadingIssue,
    check_bill_reading,
    check_charge_products,
    validate_bill,
)
from app.services.billing.models import BillData

logger = logging.getLogger(__name__)

PROMPT_FILE = Path(__file__).resolve().parent / "prompts" / "bill_reader.md"
MAX_ATTEMPTS = 2  # la lectura y un reintento (D§5)

MSG_NOT_BILL = "La IA no devolvió los datos del recibo {name}."
MSG_REPEATED_MONTH = "Los recibos {first} y {second} son del mismo mes ({month})."
MSG_STILL_WRONG = (
    "No se pudo leer bien el recibo {name}: después de {attempts} intentos sus cifras "
    "siguen sin cuadrar ({problems}). Revísalo a mano."
)
RETRY_TEXT = (
    "Tu lectura anterior de este recibo no cuadra:\n{problems}\n\n"
    "Revisa otra vez el recibo (el texto y las imágenes) y devuelve el JSON completo. "
    "Corrige a qué sección pertenece cada cargo y las cifras de cierre de cada sección. "
    "Copia los números tal como aparecen en el recibo: no cambies ningún monto para "
    "que las sumas cuadren."
)
RETRY_INVALID_JSON = (
    "Tu respuesta anterior no es un JSON válido para el formato pedido: {details}.\n\n"
    "Revisa otra vez el recibo y devuelve solo el JSON completo, con todos los campos "
    "obligatorios y sin texto antes ni después. Copia los números tal como aparecen."
)


class BillReaderError(Exception):
    """Error del lector con un mensaje en español listo para mostrar."""

    def __init__(self, message: str, attempts: list["Attempt"] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.attempts = attempts or []  # intentos hechos antes de fallar (tokens y costo)


@dataclass(frozen=True)
class Attempt:
    """Un intento de lectura: su costo y qué no cuadró (vacío si cuadró)."""

    number: int
    usage: TokenUsage
    latency_ms: float
    problems: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BillReading:
    """Un recibo leído, con su costo y sus validaciones."""

    source: str  # nombre del archivo
    bill: BillData
    provider: str
    model: str
    usage: TokenUsage  # suma de todos los intentos
    latency_ms: float  # suma de todos los intentos
    attempts: list[Attempt]
    validation: BillValidation  # R4 (± 1): decide `valido`
    issues: list[ReadingIssue]  # revisión de los totales (± 0,01): solo avisa
    product_issues: list[ChargeProductIssue]  # cantidad × precio ≠ monto: solo avisa
    section_issues: list[SectionIssue]  # vacía: si no cuadra, se reintenta o falla


def load_prompt() -> str:
    return PROMPT_FILE.read_text(encoding="utf-8")


def drop_zero_charges(bill: BillData) -> BillData:
    """Quita los cargos con monto 0: no cambian ninguna suma (regla fija de B7)."""
    return bill.model_copy(update={"cargos": [c for c in bill.cargos if c.monto != 0]})


def normalize_bill(bill: BillData) -> BillData:
    """Ajustes de Python a lo que leyó la IA, antes de validar y guardar.

    - La hora de la demanda coincidente queda sin zona horaria, con la hora tal
      como la imprime el recibo (las horas de la sede se guardan sin zona, D§3).
    - Se quitan los cargos con monto 0.
    """
    ts = bill.demanda_coincidente_ts
    if ts is not None and ts.tzinfo is not None:
        bill = bill.model_copy(update={"demanda_coincidente_ts": ts.replace(tzinfo=None)})
    return drop_zero_charges(bill)


def _user_text(texts: list[str]) -> str:
    if not any(texts):
        return (
            "El PDF no tiene texto (es un recibo escaneado). "
            "Lee los datos solo de las imágenes adjuntas."
        )
    parts = ["Texto extraído del PDF (puede estar en desorden):"]
    for number, text in enumerate(texts, start=1):
        parts.append(f"\n--- Página {number} ---\n{text}")
    parts.append("\nLas imágenes adjuntas son las mismas páginas, en el mismo orden.")
    return "\n".join(parts)


def describe_problems(sections: list[SectionIssue], validation: BillValidation) -> list[str]:
    """Qué no cuadró, en frases cortas (para la IA y para el registro)."""
    problems = [
        f"la sección {s.numero} («{s.seccion}»): sus cargos suman {s.computed:.2f} "
        f"y su subtotal impreso es {s.printed:.2f}"
        for s in sections
    ]
    if abs(validation.diff_usd) > TOLERANCE_USD:
        problems.append(
            f"los cargos en USD con IGV suman {validation.computed_usd:.2f}; el total a pagar "
            f"en USD difiere en {validation.diff_usd:.2f}"
        )
    if abs(validation.diff_pen) > TOLERANCE_PEN:
        problems.append(
            f"los cargos en S/ con IGV suman {validation.computed_pen:.2f}; el total a pagar "
            f"en S/ difiere en {validation.diff_pen:.2f}"
        )
    return problems


def _total_usage(attempts: list[Attempt]) -> TokenUsage:
    costs = [a.usage.cost_usd for a in attempts]
    return TokenUsage(
        input_tokens=sum(a.usage.input_tokens for a in attempts),
        output_tokens=sum(a.usage.output_tokens for a in attempts),
        thinking_tokens=sum(a.usage.thinking_tokens for a in attempts),
        cost_usd=None if any(c is None for c in costs) else sum(costs),  # type: ignore[arg-type]
    )


def read_bill(pdf: bytes, client: LLMClient, source: str = "recibo") -> BillReading:
    """Lee un recibo en PDF con la IA, lo valida en Python y reintenta una vez
    si las secciones o el total no cuadran (D§5)."""
    try:
        pages = pdf_pages(pdf)
    except ValueError as error:
        raise BillReaderError(f"{source}: {error}") from None
    messages = [Message(role="user", text=_user_text([p.text for p in pages]))]
    attempts: list[Attempt] = []
    for number in range(1, MAX_ATTEMPTS + 1):
        try:
            result = client.complete(
                load_prompt(),
                messages,
                images=[p.png for p in pages],
                response_model=BillReadout,
            )
        except LLMInvalidOutputError as error:
            # Claude sin salida estructurada devolvió un JSON que no cumple el
            # formato (D§7): cuenta como un intento que no cuadró.
            problem = f"la respuesta no es un JSON válido para el formato pedido ({error.details})"
            failed = error.result
            attempts.append(Attempt(number, failed.usage, failed.latency_ms, [problem]))
            logger.warning("Recibo %s, intento %d: %s", source, number, problem)
            if number == MAX_ATTEMPTS:
                raise BillReaderError(
                    MSG_STILL_WRONG.format(name=source, attempts=MAX_ATTEMPTS, problems=problem),
                    attempts,
                ) from None
            retry = RETRY_INVALID_JSON.format(details=error.details)
            messages = [*messages, failed.message, Message(role="user", text=retry)]
            continue
        readout = result.parsed
        if not isinstance(readout, BillReadout):
            attempts.append(Attempt(number, result.usage, result.latency_ms))
            raise BillReaderError(MSG_NOT_BILL.format(name=source), attempts)
        try:
            converted = to_bill_data(readout)
        except ReadoutError as error:
            attempts.append(Attempt(number, result.usage, result.latency_ms, [error.message]))
            raise BillReaderError(f"{source}: {error.message}", attempts) from None
        bill = normalize_bill(converted)
        validation = validate_bill(bill)
        section_issues = check_sections(readout)
        problems = describe_problems(section_issues, validation)
        attempts.append(Attempt(number, result.usage, result.latency_ms, problems))
        if not problems:
            break
        logger.warning(
            "Recibo %s (%s), intento %d: no cuadra: %s",
            source,
            bill.mes,
            number,
            "; ".join(problems),
        )
        if number == MAX_ATTEMPTS:
            raise BillReaderError(
                MSG_STILL_WRONG.format(
                    name=source, attempts=MAX_ATTEMPTS, problems="; ".join(problems)
                ),
                attempts,
            )
        retry = RETRY_TEXT.format(problems="\n".join(f"- {p}" for p in problems))
        messages = [*messages, result.message, Message(role="user", text=retry)]

    # Antes de quitar cargos: así cada cargo sigue alineado con su unidad de precio.
    product_issues = check_charge_products(converted, [c.unidad_precio for c in readout.cargos])
    issues = check_bill_reading(bill)
    for issue in issues:
        logger.warning(
            "Recibo %s (%s): %s calculado %.2f, impreso %.2f (diferencia %.4f)",
            source,
            bill.mes,
            issue.check,
            issue.computed,
            issue.printed,
            issue.diff,
        )
    for product in product_issues:
        logger.warning(
            "Recibo %s (%s): en «%s», cantidad × precio da %.2f y el monto es %.2f",
            source,
            bill.mes,
            product.concepto,
            product.product,
            product.monto,
        )
    return BillReading(
        source=source,
        bill=bill,
        provider=result.provider,
        model=result.model,
        usage=_total_usage(attempts),
        latency_ms=sum(a.latency_ms for a in attempts),
        attempts=attempts,
        validation=validation,
        issues=issues,
        product_issues=product_issues,
        section_issues=section_issues,
    )


def check_unique_months(readings: list[BillReading]) -> None:
    """Dos recibos del mismo mes son un error."""
    seen: dict[str, str] = {}
    for reading in readings:
        month = reading.bill.mes
        if month in seen:
            raise BillReaderError(
                MSG_REPEATED_MONTH.format(first=seen[month], second=reading.source, month=month)
            )
        seen[month] = reading.source


def read_bills(paths: list[Path], client: LLMClient) -> list[BillReading]:
    """Lee varios recibos (uno por PDF); si uno falla, falla todo (pipeline)."""
    readings = [read_bill(path.read_bytes(), client, source=path.name) for path in paths]
    check_unique_months(readings)
    return sorted(readings, key=lambda r: r.bill.mes)
