"""Revisión por lote y formato común de las llamadas de B14."""

import json
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from app.services.agents.llm import LLMClient, LLMInvalidOutputError, Message

PROMPTS = Path(__file__).with_name("prompts")
T = TypeVar("T", bound=BaseModel)


class TextError(ValueError):
    """Problema de generación o validación que se puede mostrar en la consola."""


class TextModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Review(TextModel):
    clave: str
    problemas: list[str]


class Reviews(TextModel):
    hallazgos: list[Review]


class Draft(TextModel):
    clave: str
    titulo: str = Field(min_length=1)
    explicacion: str = Field(min_length=1)
    que_hacer: str | None


class Drafts(TextModel):
    hallazgos: list[Draft]


def ask(client: LLMClient, prompt: str, rows: list[dict[str, Any]], schema: type[T]) -> T:
    instructions = "\n".join(
        (PROMPTS / name).read_text(encoding="utf-8") for name in (prompt, "glosario.md")
    )
    try:
        result = client.complete(
            instructions,
            [Message(role="user", text=json.dumps(rows, ensure_ascii=False))],
            response_model=schema,
        )
    except LLMInvalidOutputError as error:
        raise TextError("La respuesta no cumple el formato solicitado.") from error
    if not isinstance(result.parsed, schema):
        raise TextError("La respuesta no cumple el formato solicitado.")
    return result.parsed


def review_texts(client: LLMClient, rows: list[dict[str, Any]]) -> list[Review]:
    """Devuelve una evaluación por cada hallazgo enviado."""
    return ask(client, "clarity_reviewer.md", rows, Reviews).hallazgos
