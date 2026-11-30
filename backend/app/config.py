"""Configuración de la app, leída desde backend/.env (D§11)."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Carpeta backend/: base para resolver rutas relativas sin importar desde dónde
# se ejecute el comando.
BACKEND_DIR = Path(__file__).resolve().parent.parent

API_PREFIX = "/api/v1"


class Settings(BaseSettings):
    """Variables de entorno de Sherwatt. Las de IA son opcionales (NF8)."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "sqlite:///./sherwatt.db"
    llm_provider: Literal["gemini", "claude"] = "gemini"
    llm_model: str | None = None
    gemini_api_key: str | None = None
    anthropic_api_key: str | None = None
    tipo_cambio: float = 3.45
    data_dir: Path = Path("../data")
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    @field_validator("llm_model", "gemini_api_key", "anthropic_api_key", mode="before")
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        """Un valor vacío en .env equivale a no tenerlo."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("llm_provider", mode="before")
    @classmethod
    def _normalize_provider(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("data_dir", mode="after")
    @classmethod
    def _resolve_data_dir(cls, value: Path) -> Path:
        """Las rutas relativas se resuelven respecto a backend/."""
        if not value.is_absolute():
            value = BACKEND_DIR / value
        return value.resolve()

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        """Acepta varias direcciones separadas por coma."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    """Devuelve la configuración (se lee una sola vez)."""
    return Settings()
