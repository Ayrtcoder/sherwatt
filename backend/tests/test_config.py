"""Pruebas de la configuración (D§11)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from app.config import BACKEND_DIR, Settings
from app.main import create_app


def test_defaults_match_design(settings: Settings) -> None:
    assert make_url(settings.database_url).database == str(BACKEND_DIR / "sherwatt.db")
    assert settings.llm_provider == "gemini"
    assert settings.chat_llm_provider == "claude"
    assert settings.chat_llm_model is None
    assert settings.llm_timeout_s == 120
    assert settings.llm_max_retries == 2
    assert settings.tipo_cambio == 3.45
    assert settings.cors_origins == ["http://localhost:5173"]


def test_chat_provider_and_model_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHAT_LLM_PROVIDER", " Gemini ")
    monkeypatch.setenv("CHAT_LLM_MODEL", " ")
    settings = Settings(_env_file=None)
    assert settings.chat_llm_provider == "gemini"
    assert settings.chat_llm_model is None


def test_ai_keys_are_optional_when_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "  ")
    settings = Settings(_env_file=None)
    assert settings.llm_model is None
    assert settings.gemini_api_key is None
    assert settings.anthropic_api_key is None


def test_app_starts_without_ai_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    client = TestClient(create_app(Settings(_env_file=None)))
    assert client.get("/api/v1/health").json() == {"estado": "ok"}


def test_env_example_loads(tmp_path: Path) -> None:
    """El .env.example del repositorio sirve tal cual (claves vacías)."""
    settings = Settings(_env_file=BACKEND_DIR.parent / ".env.example")
    assert settings.gemini_api_key is None
    assert settings.anthropic_api_key is None
    assert settings.llm_model is None


def test_relative_data_dir_resolves_from_backend(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATA_DIR", "../data")
    settings = Settings(_env_file=None)
    assert settings.data_dir == (BACKEND_DIR.parent / "data").resolve()


def test_relative_sqlite_url_resolves_from_backend(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./sherwatt.db")
    url = make_url(Settings(_env_file=None).database_url)
    assert url.get_backend_name() == "sqlite"
    assert url.database == str(BACKEND_DIR / "sherwatt.db")


@pytest.mark.parametrize(
    "database_url",
    [
        "sqlite://",
        "sqlite:///:memory:",
        "postgresql://usuario:clave@localhost:5432/sherwatt",
    ],
)
def test_other_database_urls_are_kept(monkeypatch: pytest.MonkeyPatch, database_url: str) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    assert Settings(_env_file=None).database_url == database_url


def test_absolute_sqlite_url_is_kept(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'otra.db'}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    assert Settings(_env_file=None).database_url == database_url


def test_absolute_data_dir_is_kept(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    assert Settings(_env_file=None).data_dir == tmp_path.resolve()


def test_cors_origins_accepts_comma_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173, http://127.0.0.1:5173")
    settings = Settings(_env_file=None)
    assert settings.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_provider_is_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", " Claude ")
    assert Settings(_env_file=None).llm_provider == "claude"


def test_unknown_provider_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "otro")
    with pytest.raises(ValueError):
        Settings(_env_file=None)
