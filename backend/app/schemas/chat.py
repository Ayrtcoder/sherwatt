"""POST /sedes/{id}/chat (D§8)."""

from typing import Literal

from app.schemas.base import ContractModel


class MensajeChat(ContractModel):
    rol: Literal["usuario", "asistente"]
    texto: str


class ChatPedido(ContractModel):
    mensaje: str
    historial: list[MensajeChat]


class ChatRespuesta(ContractModel):
    respuesta: str
    fuentes: list[str]
