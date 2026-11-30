"""Ruta para comprobar que la API está levantada."""

from fastapi import APIRouter

from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Responde {"estado": "ok"} si la API está levantada."""
    return HealthResponse(estado="ok")
