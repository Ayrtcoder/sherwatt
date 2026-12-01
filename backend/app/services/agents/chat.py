"""Chat de una sede (B16, D§7): pregunta → herramientas → respuesta con fuentes.

La IA pide herramientas (chat_tools.py) y redacta. Python ejecuta las
herramientas, comprueba que cada cifra de la respuesta salga de sus resultados
(NF1) y arma las fuentes. Si una cifra no sale de ahí, hay un reintento con la
observación; si vuelve a fallar, se responde que no se tiene ese dato.
"""

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Literal

from sqlmodel import Session

from app.config import Settings
from app.schemas.chat import ChatPedido, ChatRespuesta, MensajeChat
from app.services import site_views
from app.services.agents.chat_tools import ChatContext, ToolRun, run_tool, tool_specs
from app.services.agents.llm import (
    DEFAULT_MODELS,
    LLMClient,
    LLMError,
    Message,
    get_llm_client,
)
from app.services.errors import ServiceError, ServiceUnavailableError

logger = logging.getLogger(__name__)

PROMPTS = Path(__file__).with_name("prompts")
MAX_CALLS = 5  # llamadas a la IA por pregunta, incluido el reintento de NF1
MAX_HISTORY = 10  # mensajes del historial que se envían
MAX_TEXT = 1_000  # caracteres por mensaje
CHAT_MAX_OUTPUT_TOKENS = 1_500

SAFE_ANSWER = (
    "No tengo ese dato calculado para esta sede. Puedes revisarlo en las pantallas de la "
    "sede o preguntarme de otra forma."
)
MSG_BAD_QUESTION = "Escribe una pregunta de hasta 1 000 caracteres."
MSG_BUSY = "El chat está ocupado; intenta de nuevo en un minuto."
MSG_UNAVAILABLE = "El chat no está disponible por ahora. Las demás pantallas siguen funcionando."
MSG_TRUNCATED = "La respuesta quedó incompleta; responde más corto."
MSG_EMPTY = "La respuesta llegó vacía; responde la pregunta."

# Cifras en formato es-PE: 143 799 · 127,52 · 82 · 2026. Una cifra pegada a una
# letra (TG-TR2, IE-02) es parte de un código, no una cantidad.
_GROUPED = r"\d{1,3}(?:[   ]\d{3})+(?:,\d+)?(?!\d)"
_DOTTED = r"\d{1,3}(?:\.\d{3})+(?![\d,])"
_PLAIN = r"\d+(?:[.,]\d+)?"
NUMBER = re.compile(rf"(?<![\w.,])(?:{_GROUPED}|{_DOTTED}|{_PLAIN})(?![^\W\d_])")
RATIO = re.compile(
    r"\b(?:dobles?|triples?|cu[aá]druples?|mitad(?:es)?|tercios?|cuarta parte|veces)\b", re.I
)
RATIO_KEY = "veces"
# Términos técnicos que el gerente no debe leer (regla 2, D§10); el glosario los traduce.
TECHNICAL = re.compile(r"\b(?:kwh|kw|mwh|kvarh?|vad|hvac|umas?|chillers?)\b", re.I)
MAX_SENTENCES = 4
# Fin de frase: punto, signo de cierre o puntos suspensivos seguidos de espacio o salto.
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+|\n+")

Nf1 = Literal["ok", "reintento", "respuesta_segura"]


# --- Cifras (NF1) ---------------------------------------------------------------------


def _parse(token: str) -> Decimal:
    if re.fullmatch(_DOTTED, token):
        return Decimal(token.replace(".", ""))
    clean = re.sub(r"[   ]", "", token).replace(",", ".")
    return Decimal(clean)


def numbers_in(text: str) -> list[Decimal]:
    """Cifras escritas en un texto, como números (sin signo)."""
    return [_parse(m.group()) for m in NUMBER.finditer(text)]


def numbers_in_output(value: Any) -> set[Decimal]:
    """Cifras de un resultado de herramienta: números del JSON y cifras en sus textos."""
    found: set[Decimal] = set()
    if isinstance(value, bool) or value is None:
        return found
    if isinstance(value, int | float):
        found.add(abs(Decimal(repr(value))))
    elif isinstance(value, str):
        found.update(numbers_in(value))
    elif isinstance(value, dict):
        for item in value.values():
            found |= numbers_in_output(item)
    elif isinstance(value, list):
        for item in value:
            found |= numbers_in_output(item)
    return found


def _has_key(value: Any, key: str) -> bool:
    if isinstance(value, dict):
        return key in value or any(_has_key(v, key) for v in value.values())
    if isinstance(value, list):
        return any(_has_key(v, key) for v in value)
    return False


def _decimals(number: Decimal) -> int:
    exponent = number.as_tuple().exponent
    return -exponent if isinstance(exponent, int) and exponent < 0 else 0


def matches(written: Decimal, allowed: Iterable[Decimal]) -> bool:
    """Una cifra escrita vale si es una permitida, tal cual o redondeada."""
    step = Decimal(1).scaleb(-_decimals(written))
    return any(a.quantize(step, rounding=ROUND_HALF_UP) == written for a in allowed)


@dataclass
class Evidence:
    """Lo que dejaron las herramientas de una pregunta, para revisar la respuesta."""

    runs: list[tuple[ToolRun, set[Decimal]]] = field(default_factory=list)

    def add(self, run: ToolRun) -> None:
        self.runs.append((run, numbers_in_output(run.output)))

    def allowed(self) -> set[Decimal]:
        return set().union(*(numbers for _, numbers in self.runs))

    def has_ratio(self) -> bool:
        return any(
            _has_key(run.output, RATIO_KEY) for run, _ in self.runs if not run.result.is_error
        )

    def sources(self, answer: str) -> list[str]:
        """Fuentes de los resultados que aportaron alguna cifra de la respuesta; si
        la respuesta no tiene cifras, las de todas las herramientas sin error."""
        written = numbers_in(answer)
        found: list[str] = []
        for run, numbers in self.runs:
            source = run.source
            if source is None or source in found:
                continue
            if not written or any(matches(x, numbers) for x in written):
                found.append(source)
        return found


def count_sentences(text: str) -> int:
    """Frases de un texto: separadas por . ! ? … seguidos de espacio, o por saltos de línea."""
    return len([part for part in SENTENCE_END.split(text.strip()) if part.strip()])


def check_answer(answer: str, question: str, evidence: Evidence) -> list[str]:
    """Problemas de NF1 (cifras que no salen de las herramientas ni de la pregunta)
    y términos técnicos prohibidos; todos van al mismo reintento."""
    allowed = evidence.allowed() | set(numbers_in(question))
    problems = []
    unknown = [
        m.group() for m in NUMBER.finditer(answer) if not matches(_parse(m.group()), allowed)
    ]
    if unknown:
        problems.append(
            "Estas cifras no salen de los resultados de las herramientas: "
            + "; ".join(dict.fromkeys(unknown))
            + "."
        )
    if RATIO.search(answer) and not evidence.has_ratio():
        problems.append(
            "Comparaste con palabras como «doble», «triple» o «veces», pero ninguna "
            "herramienta devolvió el campo «veces»."
        )
    sentences = count_sentences(answer)
    if sentences > MAX_SENTENCES:
        problems.append(f"La respuesta tiene {sentences} frases; usa como máximo {MAX_SENTENCES}.")
    terms = dict.fromkeys(m.group() for m in TECHNICAL.finditer(answer))
    if terms:
        problems.append(
            f"Usaste términos técnicos: {', '.join(terms)}. Dilo con las palabras del glosario."
        )
    return problems


def _observation(problems: list[str]) -> str:
    return (
        "Revisión automática: "
        + " ".join(problems)
        + " Corrige la respuesta usando solo cifras de las herramientas (puedes redondearlas y "
        "consultar otras) o di que no tienes ese dato. No hagas cuentas."
    )


# --- Conversación ---------------------------------------------------------------------


def history_messages(history: list[MensajeChat]) -> list[Message]:
    """Los últimos mensajes del historial, cortados, empezando por uno del usuario."""
    recent = [m for m in history if m.texto.strip()][-MAX_HISTORY:]
    while recent and recent[0].rol != "usuario":
        recent.pop(0)
    return [
        Message(role="user" if m.rol == "usuario" else "assistant", text=m.texto[:MAX_TEXT])
        for m in recent
    ]


@dataclass
class ChatRun:
    """Respuesta y cómo se obtuvo (para el log y la prueba manual)."""

    respuesta: ChatRespuesta
    nf1: Nf1
    llamadas: int
    herramientas: list[str]


def converse(
    question: str, history: list[MensajeChat], ctx: ChatContext, client: LLMClient
) -> ChatRun:
    """Ciclo de la pregunta: hasta MAX_CALLS llamadas a la IA, incluido el reintento."""
    system = "\n".join(
        (PROMPTS / name).read_text(encoding="utf-8") for name in ("chat.md", "glosario.md")
    )
    specs = tool_specs()
    messages = [*history_messages(history), Message(role="user", text=question)]
    evidence = Evidence()
    used: list[str] = []
    calls = 0
    retried = False
    while calls < MAX_CALLS:
        result = client.complete(system, messages, tools=specs)
        calls += 1
        messages.append(result.message)
        if result.tool_calls:
            runs = [run_tool(ctx, call) for call in result.tool_calls]
            for run in runs:
                evidence.add(run)
                used.append(run.result.name)
            messages.append(Message(role="user", tool_results=[run.result for run in runs]))
            continue
        answer = result.text.strip()
        if result.stop_reason == "max_tokens":
            problems = [MSG_TRUNCATED]
        elif not answer:
            problems = [MSG_EMPTY]
        else:
            problems = check_answer(answer, question, evidence)
        if not problems:
            nf1: Nf1 = "reintento" if retried else "ok"
            logger.info("Chat: respuesta en %d llamada(s), NF1 %s", calls, nf1)
            return ChatRun(
                ChatRespuesta(respuesta=answer, fuentes=evidence.sources(answer)), nf1, calls, used
            )
        logger.warning("Chat: la respuesta no pasó NF1 (%d problema(s))", len(problems))
        if retried:
            break
        retried = True
        messages.append(Message(role="user", text=_observation(problems)))
    logger.warning("Chat: respuesta segura tras %d llamada(s)", calls)
    return ChatRun(
        ChatRespuesta(respuesta=SAFE_ANSWER, fuentes=[]), "respuesta_segura", calls, used
    )


def get_chat_client(settings: Settings) -> LLMClient:
    """Cliente de IA del chat: CHAT_LLM_PROVIDER y CHAT_LLM_MODEL (vacío = el
    predeterminado del proveedor), con respuestas cortas. No usa LLM_MODEL."""
    provider = settings.chat_llm_provider
    return get_llm_client(
        settings,
        provider=provider,
        model=settings.chat_llm_model or DEFAULT_MODELS[provider],
        max_output_tokens=CHAT_MAX_OUTPUT_TOKENS,
    )


def reply(
    session: Session, site_id: int, pedido: ChatPedido, settings: Settings, client: LLMClient
) -> ChatRespuesta:
    """POST /sedes/{id}/chat."""
    site = site_views.ready_site(session, site_id)
    question = pedido.mensaje.strip()
    if not question or len(question) > MAX_TEXT:
        raise ServiceError(MSG_BAD_QUESTION)
    try:
        run = converse(question, pedido.historial, ChatContext(session, site, settings), client)
    except LLMError as error:
        logger.warning("Chat: la IA falló: %s", error.message)
        raise ServiceUnavailableError(MSG_BUSY if error.temporary else MSG_UNAVAILABLE) from None
    return run.respuesta
