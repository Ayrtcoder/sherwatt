"""Configuración de la app, leída desde backend/.env (D§11)."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url

# Carpeta backend/: base para resolver rutas relativas sin importar desde dónde
# se ejecute el comando.
BACKEND_DIR = Path(__file__).resolve().parent.parent

API_PREFIX = "/api/v1"

# Impuesto General a las Ventas de Perú (D§5). Regla tributaria, no de una sede.
IGV = 0.18

# Horario caro (hora punta) de la tarifa peruana, de 18:00 a 23:00 (D§4).
HORA_PUNTA_INICIO = 18
HORA_PUNTA_FIN = 23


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
    llm_timeout_s: float = Field(default=120.0, gt=0)
    llm_max_retries: int = Field(default=2, ge=0)
    # El chat (B16) tiene su propio proveedor y modelo; vacío = el predeterminado
    # del proveedor (claude-sonnet-5-5 con claude).
    chat_llm_provider: Literal["gemini", "claude"] = "claude"
    chat_llm_model: str | None = None
    # Al agregar una sede (B15): lector de plano y asesor de textos. Vacío = el
    # predeterminado del proveedor (claude-sonnet-5-5 con claude).
    plano_llm_provider: Literal["gemini", "claude"] = "claude"
    plano_llm_model: str | None = None
    textos_llm_provider: Literal["gemini", "claude"] = "claude"
    textos_llm_model: str | None = None
    gemini_api_key: str | None = None
    anthropic_api_key: str | None = None
    tipo_cambio: float = 3.45
    data_dir: Path = Path("../data")
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    @field_validator(
        "llm_model",
        "chat_llm_model",
        "plano_llm_model",
        "textos_llm_model",
        "gemini_api_key",
        "anthropic_api_key",
        mode="before",
    )
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        """Un valor vacío en .env equivale a no tenerlo."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator(
        "llm_provider",
        "chat_llm_provider",
        "plano_llm_provider",
        "textos_llm_provider",
        mode="before",
    )
    @classmethod
    def _normalize_provider(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("database_url", mode="after")
    @classmethod
    def _resolve_sqlite_path(cls, value: str) -> str:
        """Una ruta relativa de SQLite se resuelve respecto a backend/.

        Las rutas absolutas, la base en memoria y otros motores no cambian.
        """
        url = make_url(value)
        if url.get_backend_name() != "sqlite":
            return value
        database = url.database
        if not database or database == ":memory:" or database.startswith("file:"):
            return value
        path = Path(database)
        if path.is_absolute():
            return value
        return url.set(database=str((BACKEND_DIR / path).resolve())).render_as_string(
            hide_password=False
        )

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
