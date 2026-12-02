"""Configuración común de las pruebas."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ENV_VARS = (
    "DATABASE_URL",
    "LLM_PROVIDER",
    "LLM_MODEL",
    "CHAT_LLM_PROVIDER",
    "CHAT_LLM_MODEL",
    "PLANO_LLM_PROVIDER",
    "PLANO_LLM_MODEL",
    "TEXTOS_LLM_PROVIDER",
    "TEXTOS_LLM_MODEL",
    "GEMINI_API_KEY",
    "ANTHROPIC_API_KEY",
    "TIPO_CAMBIO",
    "DATA_DIR",
    "CORS_ORIGINS",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Las pruebas no dependen de las variables de la máquina."""
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def settings() -> Settings:
    """Configuración sin leer backend/.env y sin claves de IA."""
    return Settings(_env_file=None)


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings), raise_server_exceptions=False)
