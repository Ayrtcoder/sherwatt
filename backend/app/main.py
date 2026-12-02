"""Crea la app FastAPI de Sherwatt."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect

from app.api import api_router
from app.config import API_PREFIX, Settings, get_settings
from app.db import build_engine
from app.errors import register_error_handlers
from app.services.pipeline import mark_interrupted

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def close_interrupted(database_url: str) -> None:
    """Las sedes que quedaron en "procesando" por un reinicio pasan a "error"
    (B15, D§2): su tarea en segundo plano ya no existe."""
    engine = build_engine(database_url)
    try:
        if inspect(engine).has_table("sedes"):
            mark_interrupted(engine)
    finally:
        engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Arma la app: CORS, manejo de errores y rutas bajo /api/v1."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        close_interrupted(settings.database_url)
        yield

    app = FastAPI(
        title="Sherwatt API", description="El detective de tu energía.", lifespan=lifespan
    )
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
