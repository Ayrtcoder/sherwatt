"""Errores de los servicios que la API muestra al gerente (mensaje en español)."""


class ServiceError(Exception):
    """Error con código HTTP y mensaje simple. app/errors.py lo convierte en respuesta."""

    status_code = 400

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(ServiceError):
    status_code = 404


class ConflictError(ServiceError):
    status_code = 409


class ServiceUnavailableError(ServiceError):
    status_code = 503
