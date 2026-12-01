"""POST /sedes/{id}/chat (D§8). Sin lógica: llama a services/agents/chat.py."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel import Session

from app.config import Settings, get_settings
from app.db import get_session
from app.schemas.chat import ChatPedido, ChatRespuesta
from app.services.agents import chat
from app.services.agents.llm import LLMClient

router = APIRouter(prefix="/sedes", tags=["chat"])

SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def chat_client(settings: SettingsDep) -> LLMClient:
    """Cliente de IA del chat; las pruebas lo reemplazan por uno con respuestas grabadas."""
    return chat.get_chat_client(settings)


@router.post("/{site_id}/chat", response_model=ChatRespuesta)
def ask_chat(
    site_id: int,
    pedido: ChatPedido,
    session: SessionDep,
    settings: SettingsDep,
    client: Annotated[LLMClient, Depends(chat_client)],
) -> ChatRespuesta:
    """Pregunta libre sobre la sede; los números salen de herramientas de Python."""
    return chat.reply(session, site_id, pedido, settings, client)
