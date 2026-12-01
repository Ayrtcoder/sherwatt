"""Cliente de IA simulado para las pruebas de los lectores (sin llamar a la IA)."""

import io
from typing import Any

from PIL import Image, ImageDraw
from pydantic import BaseModel

from app.services.agents.llm import LLMResult, Message, TokenUsage, ToolCall

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _result(text: str, calls: list[ToolCall]) -> LLMResult:
    return LLMResult(
        text=text,
        tool_calls=calls,
        stop_reason="tool_use" if calls else "end",
        usage=TokenUsage(input_tokens=3_000, output_tokens=100, cost_usd=0.001),
        provider="fake",
        model="modelo-falso",
        latency_ms=10.0,
        message=Message(role="assistant", text=text, tool_calls=calls),
    )


def tool_reply(*calls: tuple[str, dict[str, Any]]) -> LLMResult:
    """Respuesta grabada en la que la IA pide herramientas: (nombre, argumentos)."""
    return _result(
        "", [ToolCall(id=f"llamada-{i}", name=n, arguments=a) for i, (n, a) in enumerate(calls)]
    )


def text_reply(text: str) -> LLMResult:
    """Respuesta grabada final, en texto."""
    return _result(text, [])


class FakeClient:
    """Imita LLMClient: devuelve las respuestas grabadas en orden y guarda cada llamada.
    Una respuesta puede ser un modelo (salida estructurada), un LLMResult completo
    (herramientas o texto) o una excepción."""

    provider = "fake"
    model = "modelo-falso"

    def __init__(self, *replies: BaseModel | LLMResult | Exception | None) -> None:
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []

    def complete(
        self,
        system: str,
        messages: list[Message],
        images: list[bytes] | None = None,
        tools: Any = None,
        response_model: type[BaseModel] | None = None,
        detailed_images: bool = False,
    ) -> LLMResult:
        self.requests.append(
            {
                "system": system,
                "messages": list(messages),
                "images": images or [],
                "tools": tools,
                "response_model": response_model,
                "detailed_images": detailed_images,
            }
        )
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, LLMResult):
            return reply
        return LLMResult(
            text="{}",
            parsed=reply,
            usage=TokenUsage(input_tokens=50_000, output_tokens=9_000, cost_usd=0.05),
            provider=self.provider,
            model=self.model,
            latency_ms=10.0,
            message=Message(role="assistant", text="{}"),
        )


def drawing_pdf(pages: list[tuple[int, int, bool]], dpi: int = 200) -> bytes:
    """PDF de imágenes (sin texto), una página por (ancho px, alto px, con_tinta).
    Con tinta: una cuadrícula de líneas en toda la página; si no, una marca arriba
    a la izquierda."""
    images = []
    for width, height, inked in pages:
        image = Image.new("L", (width, height), 255)
        draw = ImageDraw.Draw(image)
        if inked:
            for x in range(0, width, 40):
                draw.line((x, 0, x, height), fill=0, width=2)
        else:
            draw.rectangle((10, 10, 200, 200), fill=0)
        images.append(image)
    buffer = io.BytesIO()
    images[0].save(buffer, format="PDF", resolution=dpi, save_all=True, append_images=images[1:])
    return buffer.getvalue()
