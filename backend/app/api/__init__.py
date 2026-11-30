"""Rutas de la API, una por recurso, bajo el prefijo /api/v1."""

from fastapi import APIRouter

from app.api import health

api_router = APIRouter()
api_router.include_router(health.router)
