"""Errores de la ingesta, con mensajes simples para el gerente."""


class IngestionError(Exception):
    """El archivo de consumo no se pudo leer. El mensaje se muestra tal cual."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
