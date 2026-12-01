"""Detectores registrados (D§6). Agregar uno = un archivo + una línea en REGISTRY."""

from app.services.detectors.banco_condensadores import BancoCondensadores
from app.services.detectors.base import (
    ActionData,
    Detector,
    HallazgoData,
    SedeContext,
)
from app.services.detectors.calidad_datos import CalidadDatos
from app.services.detectors.causa_horario_caro import CausaHorarioCaro
from app.services.detectors.cobro_vad import CobroVad
from app.services.detectors.equipo_apagado import EquipoApagado
from app.services.detectors.equipos_en_paralelo import EquiposEnParalelo
from app.services.detectors.factor_potencia import FactorPotencia
from app.services.detectors.limite_contrato import LimiteContrato
from app.services.detectors.noches_anomalas import NochesAnomalas
from app.services.detectors.plano_vs_real import PlanoVsReal
from app.services.detectors.precio_energia import PrecioEnergia
from app.services.detectors.reparto_por_area import RepartoPorArea
from app.services.detectors.sin_medir import SinMedir

REGISTRY: list[Detector] = [
    # Plata (B9)
    RepartoPorArea(),
    PrecioEnergia(),
    CausaHorarioCaro(),
    FactorPotencia(),
    # Fallas (B10)
    EquipoApagado(),
    NochesAnomalas(),
    LimiteContrato(),
    CobroVad(),
    # Fallas con plano (B10b); al final para no cambiar los ids de los anteriores
    BancoCondensadores(),
    # Acciones (B11)
    EquiposEnParalelo(),
    PlanoVsReal(),
    SinMedir(),
    # Solo técnico (B11)
    CalidadDatos(),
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
