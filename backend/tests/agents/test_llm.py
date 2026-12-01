"""Cliente de IA (B6). Ninguna prueba llama a la IA: los SDK se reemplazan por
clientes simulados que devuelven respuestas grabadas."""

import json
import logging
from datetime import date
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest
from anthropic.types import Message as ClaudeMessage
from google.genai import _interactions_errors as gemini_errors
from pydantic import BaseModel

from app.config import Settings
from app.services.agents import llm
from app.services.agents.llm import (
    ClaudeClient,
    GeminiClient,
    LLMError,
    Message,
    ToolResult,
    ToolSpec,
    estimate_cost,
    get_llm_client,
    image_mime_type,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16
FAKE_KEY = "clave-de-prueba-que-no-debe-aparecer"


class Answer(BaseModel):
    capital: str
    poblacion_millones: float


TOOL = ToolSpec(
    name="gasto_por_mes",
    description="Gasto de la sede por mes, en soles.",
    parameters={
        "type": "object",
        "properties": {"mes": {"type": "string"}},
        "required": ["mes"],
    },
)


def ask(text: str = "Hola") -> list[Message]:
    return [Message(role="user", text=text)]


# --- Clientes simulados ---------------------------------------------------------------


class FakeEndpoint:
    """Devuelve (o lanza) las respuestas en orden y guarda cada solicitud."""

    def __init__(self, *responses: Any) -> None:
        self.responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    def create(self, **request: Any) -> Any:
        self.requests.append(request)
        item = self.responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def gemini(*responses: Any, **kwargs: Any) -> tuple[GeminiClient, FakeEndpoint]:
    endpoint = FakeEndpoint(*responses)
    sdk = SimpleNamespace(interactions=endpoint)
    client = GeminiClient(FAKE_KEY, sdk_client=sdk, sleep=lambda _s: None, **kwargs)
    return client, endpoint


def claude(*responses: Any, **kwargs: Any) -> tuple[ClaudeClient, FakeEndpoint]:
    endpoint = FakeEndpoint(*responses)
    sdk = SimpleNamespace(messages=endpoint)
    client = ClaudeClient(FAKE_KEY, sdk_client=sdk, sleep=lambda _s: None, **kwargs)
    return client, endpoint


def gemini_reply(
    text: str = "",
    *,
    calls: list[dict[str, Any]] | None = None,
    status: str = "completed",
    tokens: tuple[int, int, int] = (100, 20, 5),
) -> SimpleNamespace:
    steps: list[dict[str, Any]] = [{"type": "thought", "signature": "c2lnbmF0dXJh"}]
    if text:
        steps.append({"type": "model_output", "content": [{"type": "text", "text": text}]})
    for call in calls or []:
        steps.append({"type": "function_call", **call})
    return SimpleNamespace(
        status=status,
        steps=steps,
        usage=SimpleNamespace(
            total_input_tokens=tokens[0],
            total_output_tokens=tokens[1],
            total_thought_tokens=tokens[2],
        ),
    )


def claude_reply(
    text: str = "",
    *,
    tool_use: dict[str, Any] | None = None,
    stop_reason: str = "end_turn",
    tokens: tuple[int, int] = (100, 20),
) -> ClaudeMessage:
    content: list[dict[str, Any]] = []
    if text:
        content.append({"type": "text", "text": text})
    if tool_use:
        content.append({"type": "tool_use", **tool_use})
    return ClaudeMessage.model_validate(
        {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-5-5",
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": tokens[0], "output_tokens": tokens[1]},
        }
    )


def http_response(status: int) -> httpx2.Response:
    return httpx2.Response(status, request=httpx2.Request("POST", "https://ia.example/v1"))


def gemini_status_error(status: int, body: object = None) -> Exception:
    return gemini_errors.APIStatusError(
        f"Error code: {status}", response=http_response(status), body=body
    )


def claude_status_error(status: int, body: object = None) -> Exception:
    return anthropic.APIStatusError(
        f"Error code: {status}", response=http_response(status), body=body
    )


# --- Elección del proveedor -----------------------------------------------------------


def settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)


def test_provider_and_default_model_come_from_settings() -> None:
    client = get_llm_client(settings(llm_provider="gemini"))
    assert isinstance(client, GeminiClient)
    assert client.model == "gemini-3.5-flash-lite"
    client = get_llm_client(settings(llm_provider="claude"))
    assert isinstance(client, ClaudeClient)
    assert client.model == "claude-sonnet-5-5"


def test_llm_model_timeout_and_retries_are_used() -> None:
    client = get_llm_client(
        settings(llm_model="gemini-3.8-flash", llm_timeout_s=30, llm_max_retries=5)
    )
    assert client.model == "gemini-3.8-flash"
    assert client.timeout_s == 30
    assert client.max_retries == 5


def test_override_provider_ignores_model_of_other_provider() -> None:
    base = settings(llm_provider="gemini", llm_model="gemini-3.8-flash")
    assert get_llm_client(base, provider="claude").model == "claude-sonnet-5-5"
    assert get_llm_client(base, provider="claude", model="claude-x").model == "claude-x"
    assert get_llm_client(base, provider="gemini").model == "gemini-3.8-flash"


def test_unknown_provider_is_rejected() -> None:
    with pytest.raises(LLMError, match="desconocido"):
        get_llm_client(settings(), provider="otro")


@pytest.mark.parametrize(
    ("provider", "var"), [("gemini", "GEMINI_API_KEY"), ("claude", "ANTHROPIC_API_KEY")]
)
def test_missing_key_fails_only_when_calling(provider: str, var: str) -> None:
    client = get_llm_client(settings(), provider=provider)  # no falla al crearlo (NF8)
    with pytest.raises(LLMError) as error:
        client.complete("", ask())
    assert error.value.message == f"Falta configurar la clave de la IA ({var}) en backend/.env."


def test_key_is_never_shown() -> None:
    client = GeminiClient(FAKE_KEY)
    assert FAKE_KEY not in repr(client)
    assert FAKE_KEY not in str(client)


# --- Gemini ---------------------------------------------------------------------------


def test_gemini_text_call_builds_stateless_request() -> None:
    client, endpoint = gemini(gemini_reply("Lima"))
    result = client.complete("Responde corto.", ask("¿Capital del Perú?"))
    assert result.text == "Lima"
    assert result.stop_reason == "end"
    assert result.parsed is None
    [request] = endpoint.requests
    assert request["model"] == "gemini-3.5-flash-lite"
    assert request["system_instruction"] == "Responde corto."
    assert request["store"] is False
    assert request["timeout"] == 120.0
    assert request["input"] == [
        {"type": "user_input", "content": [{"type": "text", "text": "¿Capital del Perú?"}]}
    ]
    assert "tools" not in request
    assert "response_format" not in request


def test_gemini_structured_output_is_validated() -> None:
    payload = json.dumps({"capital": "Lima", "poblacion_millones": 10.1})
    client, endpoint = gemini(gemini_reply(payload))
    result = client.complete("", ask(), response_model=Answer)
    assert result.parsed == Answer(capital="Lima", poblacion_millones=10.1)
    response_format = endpoint.requests[0]["response_format"]
    assert response_format["mime_type"] == "application/json"
    assert response_format["schema"] == Answer.model_json_schema()


@pytest.mark.parametrize("bad", ['{"capital": "Lima"}', "no es json"])
def test_gemini_invalid_structured_output_is_an_error(bad: str) -> None:
    client, _ = gemini(gemini_reply(bad))
    with pytest.raises(LLMError) as error:
        client.complete("", ask(), response_model=Answer)
    assert error.value.message == llm.MSG_INVALID_OUTPUT


def test_gemini_truncated_structured_output_is_an_error() -> None:
    client, _ = gemini(gemini_reply('{"capital": "Li', status="incomplete"))
    with pytest.raises(LLMError, match="incompleta"):
        client.complete("", ask(), response_model=Answer)


def test_gemini_images_go_in_last_user_message() -> None:
    client, endpoint = gemini(gemini_reply("ok"))
    history = [
        Message(role="user", text="Primera"),
        Message(role="assistant", text="Respuesta"),
        Message(role="user", text="Mira el plano"),
    ]
    client.complete("", history, images=[PNG, JPEG])
    steps = endpoint.requests[0]["input"]
    assert [s["type"] for s in steps] == ["user_input", "model_output", "user_input"]
    assert len(steps[0]["content"]) == 1
    _, png, jpeg = steps[2]["content"]
    assert png == {"type": "image", "data": llm._b64(PNG), "mime_type": "image/png"}
    assert jpeg["mime_type"] == "image/jpeg"


def test_gemini_detailed_images_use_ultra_high_resolution() -> None:
    client, endpoint = gemini(gemini_reply("ok"), gemini_reply("ok"))
    client.complete("", ask("Mira el plano"), images=[PNG, JPEG], detailed_images=True)
    _, png, jpeg = endpoint.requests[0]["input"][0]["content"]
    assert png["resolution"] == jpeg["resolution"] == "ultra_high"
    client.complete("", ask("Mira el plano"), images=[PNG])
    assert "resolution" not in endpoint.requests[1]["input"][0]["content"][1]


def test_claude_detailed_images_change_nothing() -> None:
    client, endpoint = claude(claude_reply("ok"), claude_reply("ok"))
    client.complete("", ask("Mira"), images=[PNG], detailed_images=True)
    client.complete("", ask("Mira"), images=[PNG])
    assert endpoint.requests[0] == endpoint.requests[1]


def test_timeout_and_output_length_can_be_raised_per_agent() -> None:
    client = get_llm_client(settings(), timeout_s=600, max_output_tokens=32_000)
    assert (client.timeout_s, client.max_output_tokens) == (600, 32_000)
    client = get_llm_client(settings(llm_timeout_s=30))
    assert (client.timeout_s, client.max_output_tokens) == (30, llm.DEFAULT_MAX_OUTPUT_TOKENS)


def test_gemini_tool_round_trip_reuses_raw_steps() -> None:
    call = {"id": "call_1", "name": "gasto_por_mes", "arguments": {"mes": "2026-08"}}
    client, endpoint = gemini(gemini_reply(calls=[call]), gemini_reply("Gastaste S/ 140 000."))
    history = ask("¿Cuánto gasté en agosto?")
    first = client.complete("", history, tools=[TOOL])
    assert first.stop_reason == "tool_use"
    [tool_call] = first.tool_calls
    assert (tool_call.id, tool_call.name, tool_call.arguments) == (
        "call_1",
        "gasto_por_mes",
        {"mes": "2026-08"},
    )
    assert endpoint.requests[0]["tools"] == [
        {
            "type": "function",
            "name": "gasto_por_mes",
            "description": TOOL.description,
            "parameters": TOOL.parameters,
        }
    ]

    history += [
        first.message,
        Message(
            role="user",
            tool_results=[ToolResult(call_id="call_1", name="gasto_por_mes", content="140000")],
        ),
    ]
    second = client.complete("", history, tools=[TOOL])
    assert second.text == "Gastaste S/ 140 000."
    steps = endpoint.requests[1]["input"]
    # El turno del asistente se reenvía tal cual, con la firma del razonamiento.
    assert [s["type"] for s in steps] == [
        "user_input",
        "thought",
        "function_call",
        "function_result",
    ]
    assert steps[1]["signature"] == "c2lnbmF0dXJh"
    assert steps[3] == {
        "type": "function_result",
        "call_id": "call_1",
        "name": "gasto_por_mes",
        "result": "140000",
        "is_error": False,
    }


def test_gemini_reads_real_sdk_interaction() -> None:
    from google.genai._gaos.types.interactions import interaction as gaos_interaction

    reply = gaos_interaction.Interaction.model_validate(
        {
            "id": "v1_1",
            "status": "completed",
            "steps": [
                {"type": "thought", "signature": "c2ln"},
                {"type": "model_output", "content": [{"type": "text", "text": "Lima"}]},
            ],
            "usage": {"total_input_tokens": 12, "total_output_tokens": 3},
        }
    )
    client, _ = gemini(reply)
    result = client.complete("", ask())
    assert result.text == "Lima"
    assert result.usage.input_tokens == 12
    assert result.usage.output_tokens == 3
    assert result.message.raw is not None
    assert [s["type"] for s in result.message.raw] == ["thought", "model_output"]


# --- Claude ---------------------------------------------------------------------------


def test_claude_text_call() -> None:
    client, endpoint = claude(claude_reply("Lima"))
    result = client.complete("Responde corto.", ask("¿Capital del Perú?"))
    assert result.text == "Lima"
    [request] = endpoint.requests
    assert request["model"] == "claude-sonnet-5-5"
    assert request["system"] == "Responde corto."
    assert request["max_tokens"] == llm.DEFAULT_MAX_OUTPUT_TOKENS
    assert request["messages"] == [
        {"role": "user", "content": [{"type": "text", "text": "¿Capital del Perú?"}]}
    ]
    assert "output_config" not in request


def test_claude_structured_output_and_images() -> None:
    payload = json.dumps({"capital": "Lima", "poblacion_millones": 10.1})
    client, endpoint = claude(claude_reply(payload))
    result = client.complete("", ask("Mira"), images=[PNG], response_model=Answer)
    assert result.parsed == Answer(capital="Lima", poblacion_millones=10.1)
    request = endpoint.requests[0]
    output_format = request["output_config"]["format"]
    assert output_format["type"] == "json_schema"
    assert output_format["schema"]["additionalProperties"] is False
    image, text = request["messages"][0]["content"]
    assert image == {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": llm._b64(PNG)},
    }
    assert text == {"type": "text", "text": "Mira"}


# --- Claude con esquemas que pasan los límites de su salida estructurada (D§7) ----------


class Big(BaseModel):
    """17 campos que aceptan null (> 16): pasa el límite de Claude."""

    nombre: str
    a1: float | None = None
    a2: float | None = None
    a3: float | None = None
    a4: float | None = None
    a5: float | None = None
    a6: float | None = None
    a7: float | None = None
    a8: float | None = None
    a9: float | None = None
    a10: float | None = None
    a11: float | None = None
    a12: float | None = None
    a13: float | None = None
    a14: float | None = None
    a15: float | None = None
    a16: float | None = None
    a17: float | None = None


def test_schema_complexity_counts_optional_and_union_fields() -> None:
    from anthropic import transform_schema

    assert llm.schema_complexity(transform_schema(Answer)) == (0, 0)
    assert llm.schema_complexity(transform_schema(Big)) == (17, 17)


def test_claude_large_schema_asks_for_json_in_the_prompt() -> None:
    payload = '```json\n{"nombre": "recibo", "a1": 1.5}\n```'
    client, endpoint = claude(claude_reply(payload))
    result = client.complete("Lee el recibo.", ask("Aquí está"), response_model=Big)

    assert result.parsed == Big(nombre="recibo", a1=1.5)
    [request] = endpoint.requests
    assert "output_config" not in request
    assert request["system"].startswith("Lee el recibo.")
    assert "Responde solo con un objeto JSON válido" in request["system"]
    assert '"a17"' in request["system"]  # el esquema va en las instrucciones


def test_claude_large_schema_without_fence_also_works() -> None:
    client, _ = claude(claude_reply('{"nombre": "x"}'))
    assert client.complete("", ask(), response_model=Big).parsed == Big(nombre="x")


def test_claude_small_schema_keeps_structured_output() -> None:
    payload = json.dumps({"capital": "Lima", "poblacion_millones": 10.1})
    client, endpoint = claude(claude_reply(payload))
    client.complete("Responde.", ask(), response_model=Answer)
    [request] = endpoint.requests
    assert request["output_config"]["format"]["type"] == "json_schema"
    assert request["system"] == "Responde."


def test_claude_large_schema_invalid_json_is_a_retryable_error() -> None:
    client, _ = claude(claude_reply('{"a1": "no es número"}', tokens=(300, 40)))
    with pytest.raises(llm.LLMInvalidOutputError) as raised:
        client.complete("", ask(), response_model=Big)
    error = raised.value
    assert error.message == llm.MSG_INVALID_OUTPUT
    assert "nombre" in error.details and "a1" in error.details
    assert "no es número" not in error.details  # nunca el contenido
    # La llamada se cobró: sus tokens viajan en el error y quedan registrados.
    assert error.result.usage.input_tokens == 300
    assert error.result.message.role == "assistant"
    assert len(client.calls) == 1


def test_gemini_large_schema_is_unchanged() -> None:
    client, endpoint = gemini(gemini_reply('{"nombre": "x"}'))
    assert client.complete("", ask(), response_model=Big).parsed == Big(nombre="x")
    assert endpoint.requests[0]["response_format"]["schema"] == Big.model_json_schema()

    client, _ = gemini(gemini_reply("no es json"))
    with pytest.raises(LLMError) as raised:
        client.complete("", ask(), response_model=Big)
    assert not isinstance(raised.value, llm.LLMInvalidOutputError)


def test_claude_tool_round_trip() -> None:
    tool_use = {"id": "toolu_1", "name": "gasto_por_mes", "input": {"mes": "2026-08"}}
    client, endpoint = claude(
        claude_reply("Reviso.", tool_use=tool_use, stop_reason="tool_use"),
        claude_reply("Gastaste S/ 140 000."),
    )
    history = ask("¿Cuánto gasté en agosto?")
    first = client.complete("", history, tools=[TOOL])
    assert first.stop_reason == "tool_use"
    assert first.tool_calls[0].arguments == {"mes": "2026-08"}
    assert endpoint.requests[0]["tools"] == [
        {"name": "gasto_por_mes", "description": TOOL.description, "input_schema": TOOL.parameters}
    ]
    history += [
        first.message,
        Message(
            role="user",
            tool_results=[ToolResult(call_id="toolu_1", name="gasto_por_mes", content="140000")],
        ),
    ]
    client.complete("", history, tools=[TOOL])
    _, assistant, results = endpoint.requests[1]["messages"]
    assert assistant["role"] == "assistant"
    assert [b["type"] for b in assistant["content"]] == ["text", "tool_use"]
    assert results == {
        "role": "user",
        "content": [
            {
                "type": "tool_result",
                "tool_use_id": "toolu_1",
                "content": "140000",
                "is_error": False,
            }
        ],
    }


def test_history_from_other_provider_is_rebuilt() -> None:
    """Un turno de Gemini no se reenvía crudo a Claude."""
    client, endpoint = claude(claude_reply("ok"))
    gemini_turn = Message(
        role="assistant", text="Hola", provider="gemini", raw=[{"type": "thought"}]
    )
    client.complete("", [*ask("a"), gemini_turn, *ask("b")])
    assistant = endpoint.requests[0]["messages"][1]
    assert assistant == {"role": "assistant", "content": [{"type": "text", "text": "Hola"}]}


def test_claude_refusal_is_an_error() -> None:
    client, _ = claude(claude_reply("", stop_reason="refusal"))
    with pytest.raises(LLMError) as error:
        client.complete("", ask())
    assert error.value.message == llm.MSG_REFUSAL


def test_claude_max_tokens_without_model_returns_text() -> None:
    client, _ = claude(claude_reply("Texto cort", stop_reason="max_tokens"))
    result = client.complete("", ask())
    assert result.stop_reason == "max_tokens"
    assert result.text == "Texto cort"


# --- Reintentos y errores -------------------------------------------------------------


def test_temporary_errors_are_retried() -> None:
    waits: list[float] = []
    client, endpoint = gemini(
        gemini_status_error(503), gemini_status_error(500), gemini_reply("ok")
    )
    client._sleep = waits.append
    result = client.complete("", ask())
    assert result.text == "ok"
    assert len(endpoint.requests) == 3
    assert len(waits) == 2
    assert waits[0] < waits[1]
    assert client.calls[-1].attempts == 3


def test_retries_stop_after_max_retries() -> None:
    client, endpoint = claude(*[claude_status_error(529) for _ in range(3)], max_retries=2)
    with pytest.raises(LLMError) as error:
        client.complete("", ask())
    assert len(endpoint.requests) == 3
    assert error.value.message == llm.MSG_SERVER
    assert error.value.temporary


def test_daily_quota_is_not_retried() -> None:
    body = {
        "error": {
            "code": 429,
            "status": "RESOURCE_EXHAUSTED",
            "details": [
                {"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}
            ],
        }
    }
    client, endpoint = gemini(gemini_status_error(429, body), gemini_reply("no llega"))
    with pytest.raises(LLMError) as error:
        client.complete("", ask())
    assert len(endpoint.requests) == 1
    assert error.value.message == (
        "Se agotó la cuota diaria de la IA; intenta mañana o activa la facturación."
    )


def test_per_minute_rate_limit_is_retried() -> None:
    body = {"error": {"details": [{"violations": [{"quotaId": "RequestsPerMinute"}]}]}}
    client, endpoint = gemini(gemini_status_error(429, body), gemini_reply("ok"))
    assert client.complete("", ask()).text == "ok"
    assert len(endpoint.requests) == 2


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (401, None, llm.MSG_AUTH.format(var="ANTHROPIC_API_KEY")),
        (403, None, llm.MSG_AUTH.format(var="ANTHROPIC_API_KEY")),
        (404, None, llm.MSG_NOT_FOUND.format(model="claude-sonnet-5-5")),
        (400, {"error": {"message": "Your credit balance is too low"}}, llm.MSG_BILLING),
        (400, None, llm.MSG_BAD_REQUEST),
    ],
)
def test_permanent_errors_are_not_retried(status: int, body: object, message: str) -> None:
    client, endpoint = claude(claude_status_error(status, body), claude_reply("no llega"))
    with pytest.raises(LLMError) as error:
        client.complete("", ask())
    assert len(endpoint.requests) == 1
    assert error.value.message == message
    assert not error.value.temporary


def test_timeout_and_connection_errors() -> None:
    request = httpx2.Request("POST", "https://ia.example/v1")
    client, endpoint = claude(
        anthropic.APITimeoutError(request=request),
        anthropic.APIConnectionError(request=request),
        anthropic.APITimeoutError(request=request),
        timeout_s=120,
    )
    with pytest.raises(LLMError) as error:
        client.complete("", ask())
    assert len(endpoint.requests) == 3
    assert (
        error.value.message
        == "La IA tardó demasiado en responder (más de 120 s); intenta de nuevo."
    )


def test_gemini_timeout_error_class() -> None:
    request = httpx2.Request("POST", "https://ia.example/v1")
    client, _ = gemini(*[gemini_errors.APITimeoutError(request=request) for _ in range(3)])
    with pytest.raises(LLMError, match="tardó demasiado"):
        client.complete("", ask())


def test_error_message_has_no_trace_or_key() -> None:
    client, _ = claude(claude_status_error(401, {"error": {"message": FAKE_KEY}}))
    with pytest.raises(LLMError) as error:
        client.complete("", ask())
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__
    assert FAKE_KEY not in str(error.value)
    assert "Traceback" not in str(error.value)


def test_bad_image_is_rejected() -> None:
    with pytest.raises(LLMError, match="PNG"):
        image_mime_type(b"%PDF-1.7")


# --- Registro de tokens (NF4) ---------------------------------------------------------


def test_each_call_logs_tokens_and_cost(caplog: pytest.LogCaptureFixture) -> None:
    client, _ = gemini(gemini_reply("a", tokens=(1_000_000, 100_000, 100_000)), gemini_reply("b"))
    with caplog.at_level(logging.INFO, logger=llm.__name__):
        first = client.complete("", ask())
        client.complete("", ask())
    assert first.usage.input_tokens == 1_000_000
    assert first.usage.thinking_tokens == 100_000
    # 1 M de entrada a 0,30 + 200 000 de salida y razonamiento a 2,50 por millón.
    assert first.usage.cost_usd == pytest.approx(0.30 + 0.50)
    assert len(client.calls) == 2
    assert client.total_cost_usd() == pytest.approx(0.80 + (100 * 0.30 + 25 * 2.50) / 1e6)
    lines = [r.getMessage() for r in caplog.records if "tokens de entrada" in r.getMessage()]
    assert len(lines) == 2
    assert "gemini-3.5-flash-lite: 1000000 tokens de entrada, 100000 de salida" in lines[0]
    assert all(FAKE_KEY not in r.getMessage() for r in caplog.records)


def test_claude_usage_counts_cache_tokens() -> None:
    reply = claude_reply("ok")
    reply.usage.cache_read_input_tokens = 50
    client, _ = claude(reply)
    usage = client.complete("", ask()).usage
    assert usage.input_tokens == 150
    assert usage.cost_usd == pytest.approx((150 * 2 + 20 * 10) / 1e6)


def test_price_tiers_by_date() -> None:
    assert estimate_cost("gemini-3.8-flash", 1_000_000, 0, on=date(2026, 12, 31)) == 0.75
    assert estimate_cost("gemini-3.8-flash", 1_000_000, 0, on=date(2027, 1, 1)) == 1.50
    assert estimate_cost("claude-sonnet-5-5", 0, 1_000_000) == 10.0
    assert estimate_cost("modelo-sin-precio", 1, 1) is None
