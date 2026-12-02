"""Chat (B16) con respuestas grabadas: ciclo de herramientas, NF1, fuentes e historial."""

from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlmodel import Session

from app.models import Site
from app.schemas.chat import MensajeChat
from app.services.agents.chat import (
    MAX_CALLS,
    MAX_HISTORY,
    MAX_TEXT,
    SAFE_ANSWER,
    ChatRun,
    converse,
    count_sentences,
    history_messages,
    matches,
    numbers_in,
)
from app.services.agents.chat_tools import ChatContext
from app.services.agents.llm import LLMResult
from tests.agents.fakes import FakeClient, text_reply, tool_reply
from tests.chat_demo import demo_engine
from tests.test_api_sedes import example

OFF_TOPIC = "Solo puedo ayudarte con la energía y los gastos de luz de tus sedes."
CA91_QUESTION = "¿Por qué pagué más en septiembre si consumí menos?"
BILLS_SOURCE = "Recibos de luz, abril a septiembre de 2026"


@pytest.fixture(scope="module")
def ctx(tmp_path_factory: pytest.TempPathFactory) -> Iterator[ChatContext]:
    engine, settings = demo_engine(tmp_path_factory.mktemp("chat"))
    with Session(engine) as session:
        site = session.get(Site, 1)
        assert site is not None
        yield ChatContext(session, site, settings)
    engine.dispose()


def ask(
    ctx: ChatContext,
    question: str,
    *replies: LLMResult,
    history: list[MensajeChat] | None = None,
) -> tuple[ChatRun, FakeClient]:
    client = FakeClient(*replies)
    run = converse(question, history or [], ctx, client)
    return run, client


# --- CA9.1 y CA9.2 --------------------------------------------------------------------


def test_ca91_september_price(ctx: ChatContext) -> None:
    expected = example("chat_respuesta.json")
    run, client = ask(
        ctx,
        CA91_QUESTION,
        tool_reply(("listar_hallazgos", {})),
        tool_reply(("detalle_hallazgo", {"id": 2}), ("gasto_por_mes", {})),
        text_reply(expected["respuesta"]),
    )
    assert run.respuesta.model_dump() == expected
    assert run.nf1 == "ok"
    assert run.llamadas == 3
    assert run.herramientas == ["listar_hallazgos", "detalle_hallazgo", "gasto_por_mes"]
    # Cada llamada lleva las 7 herramientas, el prompt del chat y el glosario.
    first = client.requests[0]
    assert len(first["tools"]) == 7
    assert "Solo puedo ayudarte" in first["system"] and "glosario" in first["system"]
    # Los resultados vuelven a la IA en el turno siguiente, con el mismo id.
    results = client.requests[2]["messages"][-1].tool_results
    assert [r.call_id for r in results] == ["llamada-0", "llamada-1"]
    assert "114.01" in results[0].content


def test_ca92_off_topic(ctx: ChatContext) -> None:
    run, client = ask(ctx, "¿Cuál es la capital de Francia?", text_reply(OFF_TOPIC))
    assert run.respuesta.respuesta == OFF_TOPIC
    assert run.respuesta.fuentes == []
    assert run.nf1 == "ok" and run.llamadas == 1


# --- NF1 ------------------------------------------------------------------------------


def test_invented_number_is_retried(ctx: ChatContext) -> None:
    run, client = ask(
        ctx,
        "¿Cuánto gasta el aire acondicionado al mes?",
        tool_reply(("gasto_por_area", {})),
        text_reply("Tu aire acondicionado cuesta S/ 70 000 al mes."),
        text_reply("Tu aire acondicionado cuesta S/ 62 740 al mes, el 44 % del total."),
    )
    assert run.nf1 == "reintento"
    assert run.respuesta.respuesta.startswith("Tu aire acondicionado cuesta S/ 62 740")
    assert run.respuesta.fuentes == ["Consumo de Zeia y recibos, abril a septiembre de 2026"]
    observation = client.requests[2]["messages"][-1].text
    assert observation.startswith("Revisión automática") and "70 000" in observation


def test_invented_twice_gives_safe_answer(ctx: ChatContext) -> None:
    wrong = text_reply("Tu aire acondicionado cuesta S/ 70 000 al mes.")
    run, client = ask(ctx, "¿Y el aire?", tool_reply(("gasto_por_area", {})), wrong, wrong)
    assert run.respuesta.respuesta == SAFE_ANSWER
    assert run.respuesta.fuentes == []
    assert run.nf1 == "respuesta_segura" and run.llamadas == 3


def test_history_numbers_do_not_count(ctx: ChatContext) -> None:
    history = [
        MensajeChat(rol="usuario", texto="¿Cuánto gasto al mes?"),
        MensajeChat(rol="asistente", texto="En promedio S/ 143 799 al mes."),
    ]
    repeat = text_reply("Como te dije, S/ 143 799 al mes.")
    run, _ = ask(ctx, "¿Me lo repites?", repeat, repeat, history=history)
    assert run.nf1 == "respuesta_segura"


def test_ratio_words_need_a_ratio_from_python(ctx: ChatContext) -> None:
    run, client = ask(
        ctx,
        "¿Septiembre fue caro?",
        tool_reply(("gasto_por_mes", {})),
        text_reply("Sí: en septiembre la unidad costó el triple, 127,52 dólares."),
        text_reply("Sí: en septiembre cada unidad costó 127,52 dólares."),
    )
    assert run.nf1 == "reintento"
    assert "veces" in client.requests[2]["messages"][-1].text


def test_technical_terms_are_retried(ctx: ChatContext) -> None:
    run, client = ask(
        ctx,
        "¿Cuánto consumí en septiembre?",
        tool_reply(("gasto_por_mes", {})),
        text_reply("En septiembre usaste 213 570 kWh; el chiller y el VAD pesan."),
        text_reply("En septiembre usaste 213 570 unidades de electricidad."),
    )
    assert run.nf1 == "reintento"
    observation = client.requests[2]["messages"][-1].text
    assert "kWh, chiller, VAD" in observation and "glosario" in observation


def test_more_than_four_sentences_is_retried(ctx: ChatContext) -> None:
    long = text_reply("Gastas S/ 62 740. Es el 44 %. Es estimado. Es el aire.\nRevisa el contrato.")
    short = text_reply("Tu aire acondicionado gasta S/ 62 740 al mes, el 44 % del total.")
    run, client = ask(ctx, "¿Y el aire?", tool_reply(("gasto_por_area", {})), long, short)
    assert run.nf1 == "reintento"
    assert "5 frases" in client.requests[2]["messages"][-1].text


@pytest.mark.parametrize(
    ("text", "sentences"),
    [
        ("Una frase.", 1),
        ("Pagaste S/ 192 628. El precio llegó a 127,52 dólares por unidad.", 2),
        ("¿Por qué? Porque subió el precio! Revisa el contrato… Hazlo ya.", 4),
        ("Primera línea sin punto\n\nSegunda línea.", 2),
    ],
)
def test_count_sentences(text: str, sentences: int) -> None:
    assert count_sentences(text) == sentences


def test_technical_terms_twice_give_safe_answer(ctx: ChatContext) -> None:
    technical = text_reply("Tu aire acondicionado llega a 393,9 kW.")
    run, _ = ask(
        ctx,
        "¿Cuánto usa el aire a la vez?",
        tool_reply(("consumo_equipo", {"equipo": "aire acondicionado"})),
        technical,
        technical,
    )
    assert run.respuesta.respuesta == SAFE_ANSWER


def test_missing_month_says_so(ctx: ChatContext) -> None:
    run, _ = ask(
        ctx,
        "¿Cuánto pagué en diciembre de 2025?",
        tool_reply(("cargos_recibo", {"mes": "2025-12"})),
        text_reply(
            "No tengo el recibo de diciembre de 2025. Tengo recibos de abril a septiembre de 2026."
        ),
    )
    assert run.nf1 == "ok"
    assert run.respuesta.fuentes == []  # el único resultado fue un error


def test_unknown_tool_returns_error_to_the_model(ctx: ChatContext) -> None:
    run, client = ask(ctx, "Hola", tool_reply(("borrar_todo", {})), text_reply(OFF_TOPIC))
    [result] = client.requests[1]["messages"][-1].tool_results
    assert result.is_error and "no existe" in result.content
    assert run.nf1 == "ok"


def test_call_limit(ctx: ChatContext) -> None:
    loop = [tool_reply(("resumen_sede", {})) for _ in range(MAX_CALLS)]
    run, client = ask(ctx, "¿Cuánto gasto?", *loop)
    assert run.respuesta.respuesta == SAFE_ANSWER
    assert run.llamadas == MAX_CALLS == len(client.requests)


def test_truncated_answer_is_retried(ctx: ChatContext) -> None:
    cut = text_reply("Tu sede gasta")
    cut.stop_reason = "max_tokens"
    run, _ = ask(ctx, "¿Gasto?", cut, text_reply("No tengo ese dato."))
    assert run.nf1 == "reintento"


def test_sources_without_numbers_are_all_consulted_tools(ctx: ChatContext) -> None:
    run, _ = ask(
        ctx,
        "¿Qué está fallando?",
        tool_reply(("listar_hallazgos", {}), ("gasto_por_mes", {})),
        text_reply("Lo más urgente es revisar qué queda prendido de noche."),
    )
    assert run.respuesta.fuentes == ["Hallazgos de Sherwatt para esta sede", BILLS_SOURCE]


# --- Ayudas ---------------------------------------------------------------------------


def test_history_is_trimmed() -> None:
    history = [
        MensajeChat(rol="usuario" if i % 2 == 0 else "asistente", texto=f"m{i} " + "x" * 2000)
        for i in range(15)
    ]
    messages = history_messages(history)
    assert len(messages) <= MAX_HISTORY
    assert messages[0].role == "user"  # nunca empieza con la IA
    assert messages[-1].text.startswith("m14")
    assert all(len(m.text) == MAX_TEXT for m in messages)


def test_numbers_in_spanish_format() -> None:
    text = "S/ 143 799 al mes, 127,52 dólares, 82 %, TG-TR2, entre 18:00 y 23:00, 1.286 y 2026."
    assert numbers_in(text) == [
        Decimal("143799"),
        Decimal("127.52"),
        Decimal("82"),
        Decimal("18"),
        Decimal("00"),
        Decimal("23"),
        Decimal("00"),
        Decimal("1286"),
        Decimal("2026"),
    ]


@pytest.mark.parametrize(
    ("written", "allowed", "result"),
    [
        ("114", "114.01", True),
        ("39", "38.98", True),
        ("127.5", "127.52", True),
        ("127.52", "127.52", True),
        ("115", "114.01", False),
        ("127.53", "127.52", False),
        ("106000", "62740", False),
    ],
)
def test_rounding_is_allowed_but_not_new_numbers(written: str, allowed: str, result: bool) -> None:
    assert matches(Decimal(written), [Decimal(allowed)]) is result
