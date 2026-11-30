"""Respuesta de GET /health (D§8)."""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    estado: Literal["ok"]
