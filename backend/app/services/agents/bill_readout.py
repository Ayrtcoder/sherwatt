"""Respuesta de la IA para un recibo y su conversión a `BillData` (D§5, D§7).

La IA solo lee: devuelve las secciones del recibo con su subtotal, IGV y total
impresos, y la sección de cada cargo. Python decide si cada cargo lleva IGV
(IGV impreso de su sección > 0). Las secciones no se guardan: el formato
guardado sigue siendo `BillData`.
"""

from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import ChargeCategory, Currency
from app.services.billing.calculations import READING_TOLERANCE
from app.services.billing.models import BillData, ChargeData

MSG_UNKNOWN_SECTION = (
    "La lectura del recibo no es confiable: el cargo «{concepto}» está en la sección "
    "{seccion}, que no aparece en la lista de secciones."
)
MSG_REPEATED_SECTION = "La lectura del recibo repite la sección número {numero}."


class SectionRead(BaseModel):
    """Una sección del recibo, con sus cifras tal como aparecen."""

    numero: int = Field(description="1, 2, 3… en el orden en que aparecen en el recibo")
    nombre: str = Field(description="Título de la sección o de su grupo de cargos")
    moneda: Currency
    subtotal: float | None = Field(default=None, description="Subtotal impreso; null si no hay")
    igv: float | None = Field(
        default=None,
        description="IGV impreso de la sección; 0 si dice 0,00; null si no tiene línea de IGV",
    )
    total: float | None = Field(default=None, description="Total impreso; null si no hay")


class ChargeRead(BaseModel):
    """Un cargo tal como aparece en el recibo. El IGV lo decide Python."""

    concepto: str = Field(description="Texto del cargo tal como aparece en el recibo")
    categoria: ChargeCategory
    cantidad: float | None = None
    unidad: str | None = None
    precio_unitario: float | None = None
    unidad_precio: str | None = Field(
        default=None,
        description='Unidad de la columna del precio tal como aparece, ej. "ctm. S/./kWh"',
    )
    monto: float = Field(description="Monto de la línea, sin IGV")
    moneda: Currency
    seccion: int = Field(description="Número de la sección donde está el cargo")


class BillReadout(BaseModel):
    """Lo que devuelve la IA por recibo: los datos de BillData, sin lleva_igv,
    más las secciones y la sección de cada cargo."""

    mes: str = Field(pattern=r"^\d{4}-\d{2}$", description="AAAA-MM")
    proveedor: str | None = None
    potencia_contratada_punta_kw: float | None = None
    potencia_contratada_fuera_punta_kw: float | None = None
    demanda_max_punta_kw: float | None = None
    demanda_max_fuera_punta_kw: float | None = None
    demanda_coincidente_kw: float | None = None
    demanda_coincidente_ts: datetime | None = None
    energia_mwh: float | None = None
    energia_punta_mwh: float | None = None
    energia_fuera_punta_mwh: float | None = None
    precio_energia_usd_mwh: float | None = None
    secciones: list[SectionRead]
    cargos: list[ChargeRead]
    subtotal_usd: float | None = None
    subtotal_peajes_pen: float | None = None
    total_usd: float = Field(description='"Total a pagar" en USD, con IGV')
    total_pen: float = Field(description='"Total a pagar" en S/, con IGV')


class ReadoutError(Exception):
    """La respuesta de la IA no se puede convertir sin adivinar."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class SectionIssue:
    """Los cargos de una sección no suman su subtotal impreso (± 0,01)."""

    numero: int
    seccion: str
    computed: float
    printed: float
    diff: float  # calculado − impreso


def _sections(readout: BillReadout) -> dict[int, SectionRead]:
    sections: dict[int, SectionRead] = {}
    for section in readout.secciones:
        if section.numero in sections:
            raise ReadoutError(MSG_REPEATED_SECTION.format(numero=section.numero))
        sections[section.numero] = section
    return sections


def to_bill_data(readout: BillReadout) -> BillData:
    """Convierte la lectura a BillData: lleva_igv = (IGV impreso de su sección > 0).

    Los cargos quedan en el mismo orden que `readout.cargos`. `seccion` y
    `unidad_precio` no se guardan.
    """
    sections = _sections(readout)
    charges: list[ChargeData] = []
    for charge in readout.cargos:
        section = sections.get(charge.seccion)
        if section is None:
            raise ReadoutError(
                MSG_UNKNOWN_SECTION.format(concepto=charge.concepto, seccion=charge.seccion)
            )
        charges.append(
            ChargeData(
                **charge.model_dump(exclude={"seccion", "unidad_precio"}),
                lleva_igv=(section.igv or 0.0) > 0,
            )
        )
    data = readout.model_dump(exclude={"secciones", "cargos"})
    return BillData(**data, cargos=charges)


def check_sections(readout: BillReadout) -> list[SectionIssue]:
    """Revisión (D§5): los cargos de cada sección suman su subtotal impreso
    (± 0,01). Secciones sin subtotal no se revisan. Si falla, el lector reintenta."""
    issues: list[SectionIssue] = []
    for section in readout.secciones:
        if section.subtotal is None:
            continue
        computed = sum(c.monto for c in readout.cargos if c.seccion == section.numero)
        diff = computed - section.subtotal
        if abs(diff) > READING_TOLERANCE + 1e-9:
            issues.append(
                SectionIssue(section.numero, section.nombre, computed, section.subtotal, diff)
            )
    return issues
