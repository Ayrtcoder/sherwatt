"""Listas cerradas de valores de las tablas (D§3). Los valores van en español."""

from enum import StrEnum


class SiteStatus(StrEnum):
    PROCESSING = "procesando"
    READY = "lista"
    ERROR = "error"


class SiteStage(StrEnum):
    CONSUMPTION = "consumo"
    PLAN = "plano"
    BILLS = "recibos"
    ANALYSIS = "analisis"
    TEXTS = "textos"
    DONE = "listo"


class PowerUnit(StrEnum):
    MW = "MW"
    KW = "kW"


class EquipmentType(StrEnum):
    TRANSFORMER = "transformador"
    BOARD = "tablero"
    EQUIPMENT = "equipo"
    CAPACITOR_BANK = "banco_condensadores"


class EquipmentCertainty(StrEnum):
    CONFIRMED = "confirmado"
    TO_CONFIRM = "a_confirmar"


class ChargeCategory(StrEnum):
    ENERGY = "energia"
    DEMAND = "demanda"
    REACTIVE = "reactiva"
    OTHER = "otros"


class Currency(StrEnum):
    USD = "USD"
    PEN = "PEN"


class Screen(StrEnum):
    MONEY = "plata"
    FAULTS = "fallas"
    ACTIONS = "acciones"
    TECHNICAL = "tecnico"  # solo detalle técnico: no sale en ninguna pantalla de la API


class FindingCertainty(StrEnum):
    CONFIRMED = "confirmado"
    PROBABLE = "probable"


class Urgency(StrEnum):
    NOW = "ya"
    THIS_MONTH = "este_mes"
    PLAN = "planificar"
