"""Errores de la API en formato {"error": "mensaje simple"} (D§8)."""

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.services.errors import ServiceError

logger = logging.getLogger(__name__)

GENERIC_MESSAGE = "No pudimos completar la solicitud."

# Mensajes por defecto, en lenguaje simple, para los códigos más comunes.
DEFAULT_MESSAGES: dict[int, str] = {
    400: "La solicitud no es válida.",
    404: "No encontramos lo que buscas.",
    405: "Esta acción no está permitida aquí.",
    413: "El archivo es demasiado grande.",
    422: "Faltan datos o alguno no tiene el formato correcto.",
    500: "Algo salió mal de nuestro lado. Intenta de nuevo en unos minutos.",
}


def error_response(status_code: int, message: str) -> JSONResponse:
    """Respuesta de error con el formato del contrato."""
    return JSONResponse(status_code=status_code, content={"error": message})


def _message_for(status_code: int, detail: object) -> str:
    """Usa el detalle si es un mensaje propio; si es la frase estándar en inglés
    (por ejemplo "Not Found"), usa el mensaje por defecto en español."""
    try:
        standard_phrase = HTTPStatus(status_code).phrase
    except ValueError:
        standard_phrase = ""
    if isinstance(detail, str) and detail and detail != standard_phrase:
        return detail
    return DEFAULT_MESSAGES.get(status_code, GENERIC_MESSAGE)


async def _http_exception_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    response = error_response(exc.status_code, _message_for(exc.status_code, exc.detail))
    if exc.headers:
        response.headers.update(exc.headers)
    return response


async def _validation_exception_handler(
    _request: Request, exc: RequestValidationError
) -> JSONResponse:
    logger.info("Solicitud con datos inválidos: %s", exc.errors())
    return error_response(422, DEFAULT_MESSAGES[422])


async def _service_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ServiceError)
    return error_response(exc.status_code, exc.message)


async def _unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    # La traza queda en el log; el usuario solo ve un mensaje simple.
    logger.error("Error no controlado", exc_info=exc)
    return error_response(500, DEFAULT_MESSAGES[500])


def register_error_handlers(app: FastAPI) -> None:
    """Conecta los manejadores de error a la app."""
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(RequestValidationError, _validation_exception_handler)
    app.add_exception_handler(ServiceError, _service_error_handler)
    app.add_exception_handler(Exception, _unhandled_exception_handler)
