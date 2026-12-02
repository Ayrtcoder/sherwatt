"""Lector de plano (B8, D§2 paso 2, D§2.1, D§7).

La IA solo lee y copia. Dos pasos:
1. Clasificar las láminas (vista general y texto del PDF de cada una).
2. Leer los elementos de las láminas de unifilar general que no son de otra obra
   (vista general, recortes de 1 280 px y el texto del PDF de cada recorte).
Python arma el `PlanReadout` y lo valida (D§2.1). Si un paso no cuadra (o su
JSON no cumple el esquema), se le pide una vez más diciéndole qué no cuadró; si
vuelve a fallar, la lectura falla. Los valores los calcula `services/plan/`.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from app.services.agents.llm import LLMClient, LLMInvalidOutputError, Message, TokenUsage
from app.services.agents.plan_images import (
    IMAGE_EXTENSIONS,
    SheetImages,
    render_image,
    render_pdf,
)
from app.services.agents.plan_readout import (
    ElementsReadout,
    SheetsReadout,
    check_elements,
    check_sheets,
    sheet_key,
    to_sheets,
)
from app.services.plan.models import PlanReadout, PlanSheet
from app.services.plan.rules import prepare_readout

logger = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
SHEETS_PROMPT = PROMPTS_DIR / "plan_sheets.md"
READER_PROMPT = PROMPTS_DIR / "plan_reader.md"
MAX_ATTEMPTS = 2  # la lectura y un reintento, en cada paso
# El paso 2 devuelve decenas de elementos: más tiempo y más salida (D§7).
TIMEOUT_S = 600.0
MAX_OUTPUT_TOKENS = 32_000

STEP_SHEETS = "láminas"
STEP_DIAGRAM = "diagrama"

MSG_NO_FILES = "No hay archivos del plano para leer."
MSG_NOT_PDF = "El plano debe venir en PDF o en imagen PNG o JPG ({name})."
MSG_EMPTY = "La IA no devolvió la lectura del paso «{step}»."
MSG_NO_GENERAL = (
    "No encontramos el diagrama unifilar general en el plano (la lámina que muestra la "
    "llegada de la red, los transformadores y los tableros generales). Revisa los archivos."
)
MSG_STILL_WRONG = (
    "No se pudo leer bien el plano (paso «{step}»): después de {attempts} intentos la "
    "lectura sigue sin cuadrar ({problems}). Revísalo a mano."
)
RETRY_TEXT = (
    "Tu lectura anterior no cuadra:\n{problems}\n\n"
    "Revisa otra vez las imágenes y el texto y devuelve el JSON completo, corregido. "
    "Copia las cifras tal como aparecen en el plano: no cambies ningún número para que "
    "algo cuadre. Copia cada `codigo` exactamente como está impreso, sin agregarle "
    "texto: si dos elementos se repiten, corrige su `nombre_plano` o sus `alias`, "
    "nunca el `codigo`."
)
RETRY_INVALID_JSON = (
    "Tu respuesta anterior no es un JSON válido para el formato pedido: {details}.\n\n"
    "Devuelve solo el JSON completo, con todos los campos obligatorios y sin texto antes "
    "ni después."
)

Model = TypeVar("Model", bound=BaseModel)


@dataclass(frozen=True)
class Attempt:
    """Un intento de un paso: su costo y qué no cuadró (vacío si cuadró)."""

    step: str
    number: int
    usage: TokenUsage
    latency_ms: float
    problems: list[str] = field(default_factory=list)


class PlanReaderError(Exception):
    """Error del lector con un mensaje en español listo para mostrar."""

    def __init__(
        self,
        message: str,
        attempts: list[Attempt] | None = None,
        last_output: BaseModel | None = None,
        sheets: list[PlanSheet] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.attempts = attempts or []  # intentos hechos antes de fallar
        self.last_output = last_output  # última respuesta válida (para revisarla)
        self.sheets = sheets  # láminas del paso 1, si se llegó a leerlas


@dataclass(frozen=True)
class PlanReading:
    """El plano leído, con su costo."""

    readout: PlanReadout
    provider: str
    model: str
    attempts: list[Attempt]
    read_sheets: list[str]  # archivos de las láminas leídas en el paso 2

    @property
    def usage(self) -> TokenUsage:
        return total_usage(self.attempts)


def total_usage(attempts: list[Attempt]) -> TokenUsage:
    costs = [a.usage.cost_usd for a in attempts]
    return TokenUsage(
        input_tokens=sum(a.usage.input_tokens for a in attempts),
        output_tokens=sum(a.usage.output_tokens for a in attempts),
        thinking_tokens=sum(a.usage.thinking_tokens for a in attempts),
        cost_usd=None if any(c is None for c in costs) else sum(costs),  # type: ignore[arg-type]
    )


def load_prompt(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --- Mensajes ---------------------------------------------------------------------------


def _quote(texts: list[str]) -> str:
    return " | ".join(texts) if texts else "(sin texto)"


def sheets_message(sheets: list[SheetImages]) -> str:
    """Texto del paso 1. Las imágenes son la vista general de cada lámina, en orden."""
    parts = [
        f"El plano tiene {len(sheets)} lámina(s). Las imágenes adjuntas son la vista "
        "general de cada lámina, en este orden:"
    ]
    for number, sheet in enumerate(sheets, start=1):
        text = _quote([line.text for line in sheet.lines])
        parts.append(f"\nLámina {number} (archivo «{sheet.archivo}»). Texto del PDF: {text}")
    return "\n".join(parts)


def reading_message(sheets: list[SheetImages], plan_sheets: list[PlanSheet]) -> str:
    """Texto del paso 2: qué es cada imagen y el texto del PDF de cada recorte."""
    parts: list[str] = []
    image = 0
    for sheet, info in zip(sheets, plan_sheets, strict=True):
        parts.append(
            f"Lámina «{sheet_key(info)}» (archivo «{sheet.archivo}»): {sheet.width} × "
            f"{sheet.height} px. Usa «{sheet_key(info)}» como `lamina` de sus elementos."
        )
        image += 1
        parts.append(
            f"- Imagen {image}: vista general de la lámina completa, reducida (solo para "
            "ubicar las partes y seguir las conexiones; no leas cifras en ella)."
        )
        for tile in sheet.tiles:
            image += 1
            parts.append(f"- Imagen {image}: {tile.label}.")
        texts = [f"- {tile.name}: {_quote(tile.texts)}" for tile in sheet.tiles if tile.texts]
        if texts:
            parts.append(
                "\nTexto que trae el PDF en cada recorte (exacto, pero incompleto: muchas "
                "tablas y cifras están dibujadas y solo se ven en la imagen):"
            )
            parts.extend(texts)
        else:
            parts.append("\nEl PDF no trae texto en esta lámina: lee todo de las imágenes.")
        parts.append("")
    parts.append(
        "Los recortes se solapan: lo que cae en un borde aparece entero en el recorte "
        "vecino. Cada elemento y cada cifra van una sola vez por cada lugar del plano "
        "donde aparecen."
    )
    return "\n".join(parts)


def reading_images(sheets: list[SheetImages]) -> list[bytes]:
    images: list[bytes] = []
    for sheet in sheets:
        images.append(sheet.overview)
        images.extend(tile.png for tile in sheet.tiles)
    return images


# --- Llamadas con un reintento ----------------------------------------------------------


def _ask(
    client: LLMClient,
    step: str,
    system: str,
    text: str,
    images: list[bytes],
    response_model: type[Model],
    check: Callable[[Model], list[str]],
    attempts: list[Attempt],
) -> Model:
    """Pide un paso a la IA y lo revisa con `check`; un reintento si no cuadra."""
    messages = [Message(role="user", text=text)]
    last: Model | None = None
    for number in range(1, MAX_ATTEMPTS + 1):
        try:
            result = client.complete(
                system,
                messages,
                images=images,
                response_model=response_model,
                detailed_images=True,
            )
        except LLMInvalidOutputError as error:
            problem = f"la respuesta no es un JSON válido para el formato pedido ({error.details})"
            failed = error.result
            attempts.append(Attempt(step, number, failed.usage, failed.latency_ms, [problem]))
            logger.warning("Plano, paso %s, intento %d: %s", step, number, problem)
            if number == MAX_ATTEMPTS:
                raise PlanReaderError(
                    MSG_STILL_WRONG.format(step=step, attempts=MAX_ATTEMPTS, problems=problem),
                    attempts,
                    last,
                ) from None
            retry = RETRY_INVALID_JSON.format(details=error.details)
            messages = [*messages, failed.message, Message(role="user", text=retry)]
            continue
        parsed = result.parsed
        if not isinstance(parsed, response_model):
            attempts.append(Attempt(step, number, result.usage, result.latency_ms))
            raise PlanReaderError(MSG_EMPTY.format(step=step), attempts, last)
        last = parsed
        problems = check(parsed)
        attempts.append(Attempt(step, number, result.usage, result.latency_ms, problems))
        if not problems:
            return parsed
        logger.warning(
            "Plano, paso %s, intento %d: no cuadra: %s", step, number, "; ".join(problems)
        )
        if number == MAX_ATTEMPTS:
            raise PlanReaderError(
                MSG_STILL_WRONG.format(
                    step=step, attempts=MAX_ATTEMPTS, problems="; ".join(problems)
                ),
                attempts,
                last,
            )
        retry = RETRY_TEXT.format(problems="\n".join(f"- {p}" for p in problems))
        messages = [*messages, result.message, Message(role="user", text=retry)]
    raise AssertionError("inalcanzable")  # pragma: no cover


# --- Lector -----------------------------------------------------------------------------


def render_files(files: list[tuple[str, bytes]]) -> list[SheetImages]:
    """Láminas de todos los archivos (PDF: una por página; PNG o JPG: una), en
    orden. Lanza PlanReaderError si uno no sirve."""
    if not files:
        raise PlanReaderError(MSG_NO_FILES)
    sheets: list[SheetImages] = []
    for name, data in files:
        lower = name.lower()
        if not lower.endswith((".pdf", *IMAGE_EXTENSIONS)):
            raise PlanReaderError(MSG_NOT_PDF.format(name=name))
        try:
            if lower.endswith(".pdf"):
                sheets.extend(render_pdf(data, name))
            else:
                sheets.append(render_image(data, name))
        except ValueError as error:
            raise PlanReaderError(f"{name}: {error}") from None
    return sheets


def classify_sheets(
    sheets: list[SheetImages], client: LLMClient, attempts: list[Attempt]
) -> list[PlanSheet]:
    """Paso 1: código, título, si es unifilar general y si es de otra obra."""
    readout = _ask(
        client,
        STEP_SHEETS,
        load_prompt(SHEETS_PROMPT),
        sheets_message(sheets),
        [s.overview for s in sheets],
        SheetsReadout,
        lambda r: check_sheets(r, len(sheets)),
        attempts,
    )
    return to_sheets(readout, [s.archivo for s in sheets])


def read_plan_sheets(sheets: list[SheetImages], client: LLMClient) -> PlanReading:
    """Lee el plano ya dibujado (los dos pasos)."""
    attempts: list[Attempt] = []
    plan_sheets = classify_sheets(sheets, client, attempts)
    chosen = [
        (sheet, info)
        for sheet, info in zip(sheets, plan_sheets, strict=True)
        if info.es_unifilar_general and not info.otra_obra
    ]
    if not chosen:
        raise PlanReaderError(MSG_NO_GENERAL, attempts, sheets=plan_sheets)
    images = [sheet for sheet, _ in chosen]
    infos = [info for _, info in chosen]
    try:
        elements = _ask(
            client,
            STEP_DIAGRAM,
            load_prompt(READER_PROMPT),
            reading_message(images, infos),
            reading_images(images),
            ElementsReadout,
            lambda r: check_elements(r, plan_sheets, infos),
            attempts,
        )
    except PlanReaderError as error:
        error.sheets = plan_sheets  # el paso 1 sí se leyó: se guarda para revisarlo
        raise
    logger.info(
        "Plano leído: %d láminas, %d elementos, %d intento(s)",
        len(plan_sheets),
        len(elements.elementos),
        len(attempts),
    )
    readout = PlanReadout(laminas=plan_sheets, elementos=elements.elementos)
    return PlanReading(
        readout=prepare_readout(readout),
        provider=getattr(client, "provider", ""),
        model=getattr(client, "model", ""),
        attempts=attempts,
        read_sheets=[s.archivo for s in images],
    )


def read_plan(files: list[tuple[str, bytes]], client: LLMClient) -> PlanReading:
    """Lee el plano de una sede (uno o más PDF, en orden)."""
    return read_plan_sheets(render_files(files), client)
