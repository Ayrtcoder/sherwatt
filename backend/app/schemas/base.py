"""Base de los modelos de respuesta: un campo que no está en el contrato es error."""

from pydantic import BaseModel, ConfigDict


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorRespuesta(ContractModel):
    """Cualquier error de la API: {"error": "mensaje simple"}."""

    error: str
