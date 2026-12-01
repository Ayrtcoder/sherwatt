"""Cliente único de IA para todos los agentes (D§7).

Todas las llamadas a modelos pasan por aquí. El proveedor se elige con
`LLM_PROVIDER` y el modelo con `LLM_MODEL` (NF7). Cada llamada registra sus
tokens y su costo estimado (NF4). Los errores se convierten en `LLMError`, con
mensajes en español y sin trazas.
"""

from __future__ import annotations

import base64
import json
import logging
import random
import re
import time
from collections.abc import Callable
from datetime import date
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field, ValidationError

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

Provider = Literal["gemini", "claude"]

DEFAULT_MODELS: dict[str, str] = {
    "gemini": "gemini-3.5-flash-lite",
    "claude": "claude-sonnet-5-5",
}
KEY_VARS: dict[str, str] = {"gemini": "GEMINI_API_KEY", "claude": "ANTHROPIC_API_KEY"}

# Precios estándar en USD por millón de tokens (entrada, salida), revisados el
# 2026-11-30 en la documentación oficial (D§7). Cada tramo vale hasta la fecha
# indicada; None = sin fecha de fin. Modelo sin precio: costo desconocido.
PRICES: dict[str, list[tuple[date | None, float, float]]] = {
    "gemini-3.5-flash-lite": [(None, 0.30, 2.50)],
    "gemini-3.8-flash": [(date(2026, 12, 31), 0.75, 3.75), (None, 1.50, 7.50)],
    "claude-sonnet-5-5": [(None, 2.00, 10.00)],
}

DEFAULT_MAX_OUTPUT_TOKENS = 16_000
# Resolución de cada imagen en Gemini con detailed_images=True (D§7): 2 240 tokens
# por imagen en lugar de 1 120, para que el texto chico de un plano se lea.
GEMINI_DETAILED_RESOLUTION = "ultra_high"
# Límites documentados de la salida estructurada de Claude, por solicitud (D§7).
# Si el esquema los supera, se pide el JSON en las instrucciones y se valida aquí.
CLAUDE_MAX_OPTIONAL = 24
CLAUDE_MAX_UNION = 16
JSON_IN_PROMPT = (
    "\n\nResponde solo con un objeto JSON válido que cumpla este esquema JSON, sin "
    "texto antes ni después:\n{schema}"
)
_JSON_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)
RETRY_INITIAL_DELAY_S = 2.0
RETRY_MAX_DELAY_S = 30.0
# Códigos HTTP que indican un problema pasajero: vale la pena reintentar.
TEMPORARY_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}
DAILY_QUOTA = re.compile(r"per\s*day|perday|per_day|daily", re.IGNORECASE)

# --- Mensajes para el usuario ---------------------------------------------------------

MSG_MISSING_KEY = "Falta configurar la clave de la IA ({var}) en backend/.env."
MSG_DAILY_QUOTA = "Se agotó la cuota diaria de la IA; intenta mañana o activa la facturación."
MSG_RATE_LIMIT = "La IA recibió demasiadas consultas seguidas; espera un minuto e intenta de nuevo."
MSG_AUTH = "La clave de la IA no es válida o no tiene permiso. Revisa {var} en backend/.env."
MSG_NOT_FOUND = "El modelo de IA «{model}» no existe o tu clave no tiene acceso. Revisa LLM_MODEL."
MSG_BILLING = "La cuenta de la IA no tiene saldo; revisa la facturación del proveedor."
MSG_BAD_REQUEST = "La IA rechazó la solicitud por un problema en los datos enviados."
MSG_SERVER = "El servicio de IA no está disponible en este momento; intenta en unos minutos."
MSG_TIMEOUT = "La IA tardó demasiado en responder (más de {seconds:.0f} s); intenta de nuevo."
MSG_CONNECTION = "No se pudo conectar con el servicio de IA; revisa tu conexión a internet."
MSG_INVALID_OUTPUT = "La IA devolvió una respuesta con un formato inesperado; intenta de nuevo."
MSG_TRUNCATED = "La respuesta de la IA quedó incompleta porque superó el largo máximo."
MSG_REFUSAL = "La IA se negó a responder esta solicitud."
MSG_BAD_IMAGE = "Una de las imágenes no es PNG, JPEG, WEBP ni GIF."
MSG_UNKNOWN = "Ocurrió un error inesperado con la IA; intenta de nuevo."


class LLMError(Exception):
    """Error de la IA con un mensaje en español listo para mostrar."""

    def __init__(self, message: str, *, temporary: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.temporary = temporary


class LLMInvalidOutputError(LLMError):
    """La IA respondió, pero su JSON no cumple el esquema (solo en el camino de
    Claude sin salida estructurada, D§7). Trae qué campos fallaron (sin el
    contenido) y el resultado de la llamada (tokens, costo y el turno del
    asistente) para registrarla y reintentar."""

    def __init__(self, message: str, *, details: str, result: LLMResult) -> None:
        super().__init__(message)
        self.details = details
        self.result = result


# --- Tipos de la interfaz -------------------------------------------------------------


class ToolSpec(BaseModel):
    """Una herramienta (función de Python) que el modelo puede pedir."""

    name: str
    description: str
    parameters: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}})


class ToolCall(BaseModel):
    """El modelo pide ejecutar una herramienta."""

    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    """Resultado de una herramienta, para devolverlo al modelo."""

    call_id: str
    name: str
    content: str
    is_error: bool = False


class Message(BaseModel):
    """Un turno de la conversación."""

    role: Literal["user", "assistant"]
    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_results: list[ToolResult] = Field(default_factory=list)
    # Contenido original del proveedor (p. ej., firmas de razonamiento). Se reenvía
    # tal cual si la conversación sigue con el mismo proveedor.
    provider: str | None = None
    raw: list[dict[str, Any]] | None = None


class TokenUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    # Razonamiento informado aparte (Gemini). En Claude va dentro de output_tokens.
    thinking_tokens: int = 0
    cost_usd: float | None = None


class LLMResult(BaseModel):
    text: str
    parsed: BaseModel | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    stop_reason: Literal["end", "tool_use", "max_tokens"] = "end"
    usage: TokenUsage
    provider: str
    model: str
    latency_ms: float
    message: Message


class CallRecord(BaseModel):
    """Una línea del registro de tokens."""

    provider: str
    model: str
    usage: TokenUsage
    latency_ms: float
    attempts: int


class LLMClient(Protocol):
    def complete(
        self,
        system: str,
        messages: list[Message],
        images: list[bytes] | None = None,
        tools: list[ToolSpec] | None = None,
        response_model: type[BaseModel] | None = None,
        detailed_images: bool = False,
    ) -> LLMResult: ...


# --- Utilidades -----------------------------------------------------------------------


def estimate_cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    thinking_tokens: int = 0,
    on: date | None = None,
) -> float | None:
    """Costo estimado en USD según PRICES; None si el modelo no tiene precio."""
    tiers = PRICES.get(model)
    if not tiers:
        return None
    day = on or date.today()
    for until, price_in, price_out in tiers:
        if until is None or day <= until:
            return (input_tokens * price_in + (output_tokens + thinking_tokens) * price_out) / 1e6
    return None


def image_mime_type(data: bytes) -> str:
    """Tipo de imagen según sus primeros bytes."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    raise LLMError(MSG_BAD_IMAGE)


def schema_complexity(schema: dict[str, Any]) -> tuple[int, int]:
    """(campos opcionales, campos con más de un tipo) de un esquema JSON, contando
    el objeto raíz, sus $defs y los objetos anidados (como los cuenta Claude)."""
    optional = union = 0

    def walk(node: Any) -> None:
        nonlocal optional, union
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        required = set(node.get("required", []))
        for name, prop in (node.get("properties") or {}).items():
            optional += name not in required
            if isinstance(prop, dict) and ("anyOf" in prop or isinstance(prop.get("type"), list)):
                union += 1
        for key, value in node.items():
            if key != "required":
                walk(value)

    walk(schema)
    return optional, union


def strip_json_fence(text: str) -> str:
    """Quita un bloque de código ```json ... ``` que envuelva toda la respuesta."""
    stripped = text.strip()
    match = _JSON_FENCE.match(stripped)
    return match.group(1) if match else stripped


def _validation_details(exc: ValidationError, limit: int = 5) -> str:
    """Qué campos fallaron, sin el contenido (para el log y para el reintento)."""
    parts = [
        f"{'.'.join(str(p) for p in error['loc']) or 'raíz'}: {error['msg']}"
        for error in exc.errors(include_input=False, include_url=False)[:limit]
    ]
    extra = exc.error_count() - limit
    if extra > 0:
        parts.append(f"y {extra} error(es) más")
    return "; ".join(parts)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _status_code(exc: BaseException) -> int | None:
    for attr in ("status_code", "code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    return None


def _dump(item: Any) -> dict[str, Any]:
    if isinstance(item, dict):
        return item
    return item.model_dump(mode="json", by_alias=True, exclude_none=True)


# --- Base común -----------------------------------------------------------------------


class _Reply(BaseModel):
    """Respuesta de un proveedor, ya normalizada."""

    text: str
    tool_calls: list[ToolCall]
    stop_reason: Literal["end", "tool_use", "max_tokens", "refusal"]
    input_tokens: int
    output_tokens: int
    thinking_tokens: int = 0
    raw: list[dict[str, Any]]
    # True si el JSON se pidió en las instrucciones (Claude con esquema grande):
    # se quita el bloque ```json y un JSON inválido es LLMInvalidOutputError.
    json_in_prompt: bool = False


class _BaseClient:
    provider: str

    def __init__(
        self,
        api_key: str | None,
        model: str | None = None,
        *,
        timeout_s: float = 120.0,
        max_retries: int = 2,
        max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
        sdk_client: Any = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api_key = api_key
        self.model = model or DEFAULT_MODELS[self.provider]
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self.max_output_tokens = max_output_tokens
        self._sdk_client = sdk_client
        self._sleep = sleep
        self.calls: list[CallRecord] = []

    def __repr__(self) -> str:  # nunca muestra la clave
        return f"{type(self).__name__}(model={self.model!r})"

    def total_cost_usd(self) -> float:
        """Costo estimado acumulado de las llamadas con precio conocido."""
        return sum(c.usage.cost_usd or 0.0 for c in self.calls)

    def _sdk(self) -> Any:
        if self._sdk_client is None:
            if not self._api_key:
                raise LLMError(MSG_MISSING_KEY.format(var=KEY_VARS[self.provider]))
            self._sdk_client = self._build_sdk(self._api_key)
        return self._sdk_client

    def _build_sdk(self, api_key: str) -> Any:
        raise NotImplementedError

    def _send(
        self,
        system: str,
        messages: list[Message],
        images: list[bytes],
        tools: list[ToolSpec],
        response_model: type[BaseModel] | None,
        detailed_images: bool = False,
    ) -> _Reply:
        raise NotImplementedError

    def complete(
        self,
        system: str,
        messages: list[Message],
        images: list[bytes] | None = None,
        tools: list[ToolSpec] | None = None,
        response_model: type[BaseModel] | None = None,
        detailed_images: bool = False,
    ) -> LLMResult:
        start = time.perf_counter()
        reply, attempts = self._send_with_retries(
            system, messages, images or [], tools or [], response_model, detailed_images
        )
        latency_ms = (time.perf_counter() - start) * 1000
        usage = TokenUsage(
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            thinking_tokens=reply.thinking_tokens,
            cost_usd=estimate_cost(
                self.model, reply.input_tokens, reply.output_tokens, reply.thinking_tokens
            ),
        )
        self._log(usage, latency_ms, attempts)

        if reply.stop_reason == "refusal":
            raise LLMError(MSG_REFUSAL)
        message = Message(
            role="assistant",
            text=reply.text,
            tool_calls=reply.tool_calls,
            provider=self.provider,
            raw=reply.raw,
        )
        result = LLMResult(
            text=reply.text,
            tool_calls=reply.tool_calls,
            stop_reason=reply.stop_reason,
            usage=usage,
            provider=self.provider,
            model=self.model,
            latency_ms=latency_ms,
            message=message,
        )
        if response_model is not None and not reply.tool_calls:
            if reply.stop_reason == "max_tokens":
                raise LLMError(MSG_TRUNCATED)
            text = strip_json_fence(reply.text) if reply.json_in_prompt else reply.text
            try:
                result.parsed = response_model.model_validate_json(text)
            except ValidationError as exc:
                logger.warning(
                    "Respuesta de %s no cumple %s (%d errores)",
                    self.model,
                    response_model.__name__,
                    exc.error_count(),
                )
                if reply.json_in_prompt:
                    raise LLMInvalidOutputError(
                        MSG_INVALID_OUTPUT, details=_validation_details(exc), result=result
                    ) from None
                raise LLMError(MSG_INVALID_OUTPUT) from None
        return result

    def _send_with_retries(
        self,
        system: str,
        messages: list[Message],
        images: list[bytes],
        tools: list[ToolSpec],
        response_model: type[BaseModel] | None,
        detailed_images: bool = False,
    ) -> tuple[_Reply, int]:
        attempt = 0
        while True:
            attempt += 1
            try:
                reply = self._send(system, messages, images, tools, response_model, detailed_images)
                return reply, attempt
            except LLMError:
                raise
            except Exception as exc:  # todo error del SDK se traduce a LLMError
                error = self._translate(exc)
                if not error.temporary or attempt > self.max_retries:
                    logger.warning(
                        "Llamada a %s falló (%s, intento %d): %s",
                        self.model,
                        type(exc).__name__,
                        attempt,
                        error.message,
                    )
                    raise error from None
                delay = min(RETRY_INITIAL_DELAY_S * 2 ** (attempt - 1), RETRY_MAX_DELAY_S)
                delay += random.uniform(0, 1)
                logger.info(
                    "Error temporal de %s (%s); reintento %d de %d en %.1f s",
                    self.model,
                    type(exc).__name__,
                    attempt,
                    self.max_retries,
                    delay,
                )
                self._sleep(delay)

    def _translate(self, exc: BaseException) -> LLMError:
        """Convierte un error del SDK en LLMError (temporal o permanente)."""
        name = type(exc).__name__
        status = _status_code(exc)
        detail = f"{exc} {getattr(exc, 'body', '')}"
        if status is None:
            if "Timeout" in name or isinstance(exc, TimeoutError):
                return LLMError(MSG_TIMEOUT.format(seconds=self.timeout_s), temporary=True)
            if "Connection" in name or "Connect" in name or "Network" in name:
                return LLMError(MSG_CONNECTION, temporary=True)
            if "ContinuationInterrupted" in name:
                return LLMError(MSG_TIMEOUT.format(seconds=self.timeout_s))
            return LLMError(MSG_UNKNOWN)
        var = KEY_VARS[self.provider]
        if status == 429:
            if DAILY_QUOTA.search(detail):
                return LLMError(MSG_DAILY_QUOTA)
            return LLMError(MSG_RATE_LIMIT, temporary=True)
        if status in TEMPORARY_STATUS:
            if status == 408:
                return LLMError(MSG_TIMEOUT.format(seconds=self.timeout_s), temporary=True)
            return LLMError(MSG_SERVER, temporary=True)
        if status in (401, 403):
            return LLMError(MSG_AUTH.format(var=var))
        if status == 402 or "credit balance" in detail.lower():
            return LLMError(MSG_BILLING)
        if status == 404:
            return LLMError(MSG_NOT_FOUND.format(model=self.model))
        if 400 <= status < 500:
            return LLMError(MSG_BAD_REQUEST)
        return LLMError(MSG_SERVER, temporary=status >= 500)

    def _log(self, usage: TokenUsage, latency_ms: float, attempts: int) -> None:
        self.calls.append(
            CallRecord(
                provider=self.provider,
                model=self.model,
                usage=usage,
                latency_ms=latency_ms,
                attempts=attempts,
            )
        )
        cost = "desconocido" if usage.cost_usd is None else f"USD {usage.cost_usd:.5f}"
        logger.info(
            "IA %s %s: %d tokens de entrada, %d de salida, %d de razonamiento; "
            "%.0f ms; %d intento(s); costo estimado %s",
            self.provider,
            self.model,
            usage.input_tokens,
            usage.output_tokens,
            usage.thinking_tokens,
            latency_ms,
            attempts,
            cost,
        )


def _last_user_index(messages: list[Message]) -> int:
    for i in range(len(messages) - 1, -1, -1):
        if messages[i].role == "user":
            return i
    raise LLMError("La conversación debe tener al menos un mensaje del usuario.")


# --- Gemini (API Interactions de google-genai) ----------------------------------------

_GEMINI_OUTPUT_STEPS = {"thought", "model_output", "function_call"}


class GeminiClient(_BaseClient):
    provider = "gemini"

    def _build_sdk(self, api_key: str) -> Any:
        from google import genai
        from google.genai import types

        # Sin reintentos del SDK: los hace _send_with_retries con reglas propias.
        options = types.HttpOptions(
            timeout=int(self.timeout_s * 1000),
            retry_options=types.HttpRetryOptions(attempts=1),
        )
        return genai.Client(api_key=api_key, http_options=options)

    def _steps(
        self, messages: list[Message], images: list[bytes], detailed_images: bool = False
    ) -> list[dict[str, Any]]:
        last_user = _last_user_index(messages)
        extra = {"resolution": GEMINI_DETAILED_RESOLUTION} if detailed_images else {}
        steps: list[dict[str, Any]] = []
        for i, msg in enumerate(messages):
            if msg.role == "assistant":
                if msg.provider == self.provider and msg.raw:
                    steps.extend(msg.raw)
                    continue
                if msg.text:
                    steps.append(
                        {"type": "model_output", "content": [{"type": "text", "text": msg.text}]}
                    )
                steps.extend(
                    {"type": "function_call", "id": c.id, "name": c.name, "arguments": c.arguments}
                    for c in msg.tool_calls
                )
                continue
            steps.extend(
                {
                    "type": "function_result",
                    "call_id": r.call_id,
                    "name": r.name,
                    "result": r.content,
                    "is_error": r.is_error,
                }
                for r in msg.tool_results
            )
            content: list[dict[str, Any]] = []
            if msg.text:
                content.append({"type": "text", "text": msg.text})
            if i == last_user:
                content.extend(
                    {
                        "type": "image",
                        "data": _b64(img),
                        "mime_type": image_mime_type(img),
                        **extra,
                    }
                    for img in images
                )
            if content:
                steps.append({"type": "user_input", "content": content})
        return steps

    def _send(
        self,
        system: str,
        messages: list[Message],
        images: list[bytes],
        tools: list[ToolSpec],
        response_model: type[BaseModel] | None,
        detailed_images: bool = False,
    ) -> _Reply:
        request: dict[str, Any] = {
            "model": self.model,
            "input": self._steps(messages, images, detailed_images),
            "store": False,
            "generation_config": {"max_output_tokens": self.max_output_tokens},
        }
        if system:
            request["system_instruction"] = system
        if tools:
            request["tools"] = [
                {
                    "type": "function",
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                }
                for t in tools
            ]
        if response_model is not None:
            request["response_format"] = {
                "type": "text",
                "mime_type": "application/json",
                "schema": response_model.model_json_schema(),
            }
        interaction = self._sdk().interactions.create(**request, timeout=self.timeout_s)
        return self._parse(interaction)

    def _parse(self, interaction: Any) -> _Reply:
        steps = [_dump(s) for s in (getattr(interaction, "steps", None) or [])]
        output = [s for s in steps if s.get("type") in _GEMINI_OUTPUT_STEPS]
        calls = [
            ToolCall(id=s["id"], name=s["name"], arguments=s.get("arguments") or {})
            for s in output
            if s.get("type") == "function_call"
        ]
        text = getattr(interaction, "output_text", None)
        if not isinstance(text, str):
            text = "".join(
                part.get("text", "")
                for s in output
                if s.get("type") == "model_output"
                for part in s.get("content") or []
                if part.get("type") == "text"
            )
        status = getattr(interaction, "status", None)
        if status in ("failed", "cancelled"):
            logger.warning("Gemini terminó con estado %s", status)
            raise LLMError(MSG_SERVER, temporary=True)
        if calls:
            stop = "tool_use"
        elif status == "incomplete":
            stop = "max_tokens"
        else:
            stop = "end"
        usage = getattr(interaction, "usage", None)
        return _Reply(
            text=text,
            tool_calls=calls,
            stop_reason=stop,
            input_tokens=getattr(usage, "total_input_tokens", None) or 0,
            output_tokens=getattr(usage, "total_output_tokens", None) or 0,
            thinking_tokens=getattr(usage, "total_thought_tokens", None) or 0,
            raw=output,
        )


# --- Claude (Messages API de anthropic) -----------------------------------------------


class ClaudeClient(_BaseClient):
    provider = "claude"

    def _build_sdk(self, api_key: str) -> Any:
        import anthropic

        # Sin reintentos del SDK: los hace _send_with_retries con reglas propias.
        return anthropic.Anthropic(api_key=api_key, timeout=self.timeout_s, max_retries=0)

    def _messages(self, messages: list[Message], images: list[bytes]) -> list[dict[str, Any]]:
        last_user = _last_user_index(messages)
        result: list[dict[str, Any]] = []
        for i, msg in enumerate(messages):
            if msg.role == "assistant":
                if msg.provider == self.provider and msg.raw:
                    content = list(msg.raw)
                else:
                    content = [{"type": "text", "text": msg.text}] if msg.text else []
                    content.extend(
                        {"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments}
                        for c in msg.tool_calls
                    )
                result.append({"role": "assistant", "content": content})
                continue
            content = [
                {
                    "type": "tool_result",
                    "tool_use_id": r.call_id,
                    "content": r.content,
                    "is_error": r.is_error,
                }
                for r in msg.tool_results
            ]
            if i == last_user:
                content.extend(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": image_mime_type(img),
                            "data": _b64(img),
                        },
                    }
                    for img in images
                )
            if msg.text:
                content.append({"type": "text", "text": msg.text})
            result.append({"role": "user", "content": content})
        return result

    def _send(
        self,
        system: str,
        messages: list[Message],
        images: list[bytes],
        tools: list[ToolSpec],
        response_model: type[BaseModel] | None,
        detailed_images: bool = False,  # Claude cobra por tamaño: no cambia nada (D§7)
    ) -> _Reply:
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_output_tokens,
            "messages": self._messages(messages, images),
        }
        json_in_prompt = False
        if response_model is not None:
            from anthropic import transform_schema

            schema = transform_schema(response_model)
            optional, union = schema_complexity(schema)
            if optional > CLAUDE_MAX_OPTIONAL or union > CLAUDE_MAX_UNION:
                # Pasa los límites de la salida estructurada de Claude (D§7):
                # el JSON se pide en las instrucciones y se valida en complete().
                json_in_prompt = True
                schema_text = json.dumps(response_model.model_json_schema(), ensure_ascii=False)
                system = (system or "") + JSON_IN_PROMPT.format(schema=schema_text)
            else:
                request["output_config"] = {"format": {"type": "json_schema", "schema": schema}}
        if system:
            request["system"] = system
        if tools:
            request["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in tools
            ]
        response = self._sdk().messages.create(**request)
        reply = self._parse(response)
        reply.json_in_prompt = json_in_prompt
        return reply

    def _parse(self, response: Any) -> _Reply:
        blocks = list(getattr(response, "content", None) or [])
        text = "".join(b.text for b in blocks if getattr(b, "type", None) == "text")
        calls = [
            ToolCall(id=b.id, name=b.name, arguments=dict(b.input or {}))
            for b in blocks
            if getattr(b, "type", None) == "tool_use"
        ]
        reason = getattr(response, "stop_reason", None)
        if reason == "refusal":
            stop = "refusal"
        elif calls:
            stop = "tool_use"
        elif reason == "max_tokens":
            stop = "max_tokens"
        else:
            stop = "end"
        usage = getattr(response, "usage", None)
        input_tokens = sum(
            getattr(usage, name, None) or 0
            for name in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        )
        return _Reply(
            text=text,
            tool_calls=calls,
            stop_reason=stop,
            input_tokens=input_tokens,
            output_tokens=getattr(usage, "output_tokens", None) or 0,
            raw=[_dump(b) for b in blocks],
        )


# --- Elección del proveedor -----------------------------------------------------------

_CLIENTS: dict[str, type[_BaseClient]] = {"gemini": GeminiClient, "claude": ClaudeClient}


def get_llm_client(
    settings: Settings | None = None,
    *,
    provider: str | None = None,
    model: str | None = None,
    timeout_s: float | None = None,
    max_output_tokens: int | None = None,
) -> GeminiClient | ClaudeClient:
    """Cliente según LLM_PROVIDER y LLM_MODEL; `provider` y `model` los reemplazan.
    `timeout_s` (por defecto LLM_TIMEOUT_S) y `max_output_tokens` son para un
    agente que los necesite mayores (D§7).

    No falla si falta la clave: el error aparece al llamar a la IA (NF8).
    """
    settings = settings or get_settings()
    name = (provider or settings.llm_provider).strip().lower()
    if name not in _CLIENTS:
        raise LLMError(f"Proveedor de IA desconocido: «{name}». Usa gemini o claude.")
    if provider is not None and name != settings.llm_provider and model is None:
        chosen_model = None  # LLM_MODEL es del otro proveedor: usar el predeterminado
    else:
        chosen_model = model or settings.llm_model
    key = settings.gemini_api_key if name == "gemini" else settings.anthropic_api_key
    cls = _CLIENTS[name]
    return cls(  # type: ignore[return-value]
        key,
        chosen_model,
        timeout_s=timeout_s or settings.llm_timeout_s,
        max_retries=settings.llm_max_retries,
        max_output_tokens=max_output_tokens or DEFAULT_MAX_OUTPUT_TOKENS,
    )
