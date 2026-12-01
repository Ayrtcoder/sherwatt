"""POST /sedes/{id}/chat (B16): respuesta, errores en lenguaje simple y sin IA real."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine
from sqlmodel import Session

from app.api.chat import chat_client
from app.config import Settings
from app.models import Site, SiteStage, SiteStatus
from app.schemas.chat import ChatRespuesta
from app.services.agents.chat import (
    CHAT_MAX_OUTPUT_TOKENS,
    MSG_BAD_QUESTION,
    MSG_BUSY,
    MSG_UNAVAILABLE,
    get_chat_client,
)
from app.services.agents.llm import MSG_RATE_LIMIT, LLMError
from tests.agents.fakes import FakeClient, text_reply, tool_reply
from tests.chat_demo import demo_engine
from tests.test_api_sedes import API, example, make_client

URL = f"{API}/sedes/1/chat"
OFF_TOPIC = "Solo puedo ayudarte con la energía y los gastos de luz de tus sedes."


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Engine, Settings]]:
    engine, settings = demo_engine(tmp_path_factory.mktemp("api_chat"))
    with Session(engine) as session:
        session.add(Site(nombre="En proceso", estado=SiteStatus.PROCESSING, etapa=SiteStage.PLAN))
        session.commit()
    yield engine, settings
    engine.dispose()


def api_with(demo: tuple[Engine, Settings], fake: FakeClient) -> TestClient:
    client = make_client(*demo)
    client.app.dependency_overrides[chat_client] = lambda: fake  # type: ignore[attr-defined]
    return client


def test_chat_answers_with_sources(demo: tuple[Engine, Settings]) -> None:
    expected = example("chat_respuesta.json")
    fake = FakeClient(
        tool_reply(("detalle_hallazgo", {"id": 2}), ("gasto_por_mes", {})),
        text_reply(expected["respuesta"]),
    )
    response = api_with(demo, fake).post(URL, json=example("chat_pedido.json"))
    assert response.status_code == 200
    assert ChatRespuesta.model_validate(response.json()).model_dump() == expected
    # El historial del pedido llega a la IA antes de la pregunta.
    sent = fake.requests[0]["messages"]
    assert [m.role for m in sent] == ["user", "assistant", "user"]


def test_off_topic(demo: tuple[Engine, Settings]) -> None:
    fake = FakeClient(text_reply(OFF_TOPIC))
    body = {"mensaje": "¿Cuál es la capital de Francia?", "historial": []}
    response = api_with(demo, fake).post(URL, json=body)
    assert response.json() == {"respuesta": OFF_TOPIC, "fuentes": []}


@pytest.mark.parametrize(
    ("site", "status", "message"),
    [(99, 404, "No encontramos esa sede."), (2, 409, "La sede todavía se está procesando.")],
)
def test_site_errors(demo: tuple[Engine, Settings], site: int, status: int, message: str) -> None:
    fake = FakeClient()
    body = {"mensaje": "¿Cuánto gasto?", "historial": []}
    response = api_with(demo, fake).post(f"{API}/sedes/{site}/chat", json=body)
    assert (response.status_code, response.json()) == (status, {"error": message})
    assert fake.requests == []  # no se llamó a la IA


@pytest.mark.parametrize("question", ["   ", "x" * 1001])
def test_bad_question(demo: tuple[Engine, Settings], question: str) -> None:
    response = api_with(demo, FakeClient()).post(URL, json={"mensaje": question, "historial": []})
    assert (response.status_code, response.json()) == (400, {"error": MSG_BAD_QUESTION})


def test_invalid_body(demo: tuple[Engine, Settings]) -> None:
    response = api_with(demo, FakeClient()).post(URL, json={"historial": []})
    assert response.status_code == 422
    assert set(response.json()) == {"error"}


def test_temporary_ai_failure(demo: tuple[Engine, Settings]) -> None:
    fake = FakeClient(LLMError(MSG_RATE_LIMIT, temporary=True))
    response = api_with(demo, fake).post(URL, json={"mensaje": "¿Gasto?", "historial": []})
    assert (response.status_code, response.json()) == (503, {"error": MSG_BUSY})


def test_chat_uses_claude_sonnet_by_default() -> None:
    # LLM_MODEL es de los otros agentes: el chat no lo usa.
    settings = Settings(_env_file=None, llm_model="gemini-3.8-flash")
    client = get_chat_client(settings)
    assert (client.provider, client.model) == ("claude", "claude-sonnet-5-5")
    assert client.max_output_tokens == CHAT_MAX_OUTPUT_TOKENS
    chosen = Settings(_env_file=None, chat_llm_provider="gemini", chat_llm_model="gemini-3.8-flash")
    assert (get_chat_client(chosen).provider, get_chat_client(chosen).model) == (
        "gemini",
        "gemini-3.8-flash",
    )


def test_missing_key_hides_technical_detail(demo: tuple[Engine, Settings]) -> None:
    # El cliente real sin clave falla al llamar, antes de usar la red.
    engine, settings = demo
    no_keys = settings.model_copy(update={"gemini_api_key": None, "anthropic_api_key": None})
    client = make_client(engine, settings)
    client.app.dependency_overrides[chat_client] = lambda: get_chat_client(no_keys)  # type: ignore[attr-defined]
    response = client.post(URL, json={"mensaje": "¿Gasto?", "historial": []})
    assert (response.status_code, response.json()) == (503, {"error": MSG_UNAVAILABLE})
    assert ".env" not in response.text and "Traceback" not in response.text
