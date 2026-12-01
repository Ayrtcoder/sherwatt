"""Crea la app FastAPI de Sherwatt."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.config import API_PREFIX, Settings, get_settings
from app.errors import register_error_handlers

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Arma la app: CORS, manejo de errores y rutas bajo /api/v1."""
    settings = settings or get_settings()
    app = FastAPI(title="Sherwatt API", description="El detective de tu energía.")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Las rutas usan la misma configuración con la que se creó la app.
    app.dependency_overrides[get_settings] = lambda: settings
    register_error_handlers(app)
    app.include_router(api_router, prefix=API_PREFIX)
    return app


app = create_app()
