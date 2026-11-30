"""Detectores registrados (D§6). Agregar uno = un archivo + una línea en REGISTRY."""

from app.services.detectors.base import (
    ActionData,
    Detector,
    HallazgoData,
    SedeContext,
)
from app.services.detectors.causa_horario_caro import CausaHorarioCaro
from app.services.detectors.factor_potencia import FactorPotencia
from app.services.detectors.precio_energia import PrecioEnergia
from app.services.detectors.reparto_por_area import RepartoPorArea

REGISTRY: list[Detector] = [
    RepartoPorArea(),
    PrecioEnergia(),
    CausaHorarioCaro(),
    FactorPotencia(),
]


def run_all(ctx: SedeContext) -> list[HallazgoData]:
    """Corre todos los detectores registrados."""
    return [finding for detector in REGISTRY for finding in detector.run(ctx)]


__all__ = [
    "REGISTRY",
    "ActionData",
    "Detector",
    "HallazgoData",
    "SedeContext",
    "run_all",
]
