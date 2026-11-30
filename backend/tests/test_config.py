"""Pruebas de la configuración (D§11)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import BACKEND_DIR, Settings
from app.main import create_app


def test_defaults_match_design(settings: Settings) -> None:
    assert settings.database_url == "sqlite:///./sherwatt.db"
    assert settings.llm_provider == "gemini"
    assert settings.tipo_cambio == 3.45
    assert settings.cors_origins == ["http://localhost:5173"]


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
