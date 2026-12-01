"""Formatos del plano eléctrico (D§2, D§2.1).

- `PlanReadout`: lo que lee la IA (o la lectura manual de referencia). Solo copia:
  no elige entre cifras distintas ni suma.
- `PlanElement` y `PlanData`: lo que calcula Python a partir de la lectura; es lo
  que se guarda en data/procesado/<sede>/plano.json.
"""

from enum import StrEnum

from pydantic import BaseModel, Field

from app.models.enums import EquipmentCertainty, EquipmentType


class ReadType(StrEnum):
    """Tipo de elemento tal como lo lee la IA (más amplio que la tabla equipos)."""

    TRANSFORMER = "transformador"
    BOARD = "tablero"
    EQUIPMENT = "equipo"
    CAPACITOR_BANK = "banco_condensadores"
    CELL = "celda"  # celda de media tensión: no se carga en la base
    GENERATOR = "grupo_electrogeno"  # en la base va como "equipo"


class Magnitude(StrEnum):
    """Qué mide una cifra del plano."""

    KVA = "capacidad_kva"
    KVAR = "capacidad_kvar"
    STEP_KVAR = "escalon_kvar"  # un escalón del banco; va con `cantidad`
    INSTALLED_KW = "carga_instalada_kw"
    MAX_DEMAND_KW = "maxima_demanda_kw"
    POWER_KW = "potencia_kw"


class PlanFigure(BaseModel):
    """Una cifra impresa en el plano, sin interpretar."""

    magnitud: Magnitude
    valor: float
    cantidad: int | None = None  # solo en escalones: "4 × 10" → cantidad 4
    donde: str  # dónde está en el plano, en texto libre


class PlanSheet(BaseModel):
    """Una lámina del plano."""

    archivo: str
    codigo: str | None  # como figura en el membrete, por ejemplo "E-01"
    titulo: str | None
    es_unifilar_general: bool
    otra_obra: bool  # el membrete o una nota dicen que es de otra obra
    nota: str | None = None


class PlanElementRead(BaseModel):
    """Un elemento del plano tal como se lee."""

    codigo: str | None  # como está impreso; null si no tiene
    nombre_plano: str  # descripción tal como figura en el plano
    nombre: str  # nombre simple para el gerente
    area: str | None = None  # solo tableros generales: nombre corto del área que alimentan
    alias: list[str] = Field(default_factory=list)
    tipo: ReadType
    padre: str | None  # identificador del elemento que lo alimenta
    otros_padres: list[str] = Field(default_factory=list)
    cifras: list[PlanFigure] = Field(default_factory=list)
    lamina: str  # código de la lámina
    legible: bool = True
    nota: str | None = None


class PlanReadout(BaseModel):
    """Lectura completa del plano."""

    laminas: list[PlanSheet]
    elementos: list[PlanElementRead]


class PlanElement(BaseModel):
    """Un elemento con los valores que calcula Python (D§2.1)."""

    codigo: str  # id de /plano
    nombre: str
    area: str | None
    tipo: ReadType
    padre: str | None  # código del padre
    otros_padres: list[str]  # códigos
    potencia_diseno_kw: float | None
    capacidad_kva: float | None
    capacidad_kvar: float | None
    certeza: EquipmentCertainty
    motivos: list[str]  # por qué queda "a confirmar" (vacío si está confirmado)
    medidor: str | None  # nombre del medidor unido
    lamina: str

    @property
    def equipment_type(self) -> EquipmentType | None:
        """Tipo en la tabla equipos; None si no se carga (celdas)."""
        return {
            ReadType.TRANSFORMER: EquipmentType.TRANSFORMER,
            ReadType.BOARD: EquipmentType.BOARD,
            ReadType.EQUIPMENT: EquipmentType.EQUIPMENT,
            ReadType.CAPACITOR_BANK: EquipmentType.CAPACITOR_BANK,
            ReadType.GENERATOR: EquipmentType.EQUIPMENT,
        }.get(self.tipo)


class PlanData(BaseModel):
    """Contenido de plano.json: la lectura y lo calculado."""

    lectura: PlanReadout
    elementos: list[PlanElement]
    medidores_sin_unir: list[str]
