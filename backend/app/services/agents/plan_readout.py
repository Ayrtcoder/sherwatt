"""Lo que devuelve la IA en cada paso del lector de plano (D§2 paso 2) y sus revisiones.

- Paso 1 (`SheetsReadout`): una fila por lámina, en el orden de las imágenes.
- Paso 2 (`ElementsReadout`): los elementos del diagrama (`PlanElementRead`).
Python arma con los dos el `PlanReadout` y lo valida con las reglas de D§2.1.
"""

from pydantic import BaseModel, Field

from app.services.plan.models import PlanElementRead, PlanReadout, PlanSheet
from app.services.plan.rules import normalize, prepare_readout, validate_readout

MSG_SHEET_NUMBERS = (
    "las láminas deben ir numeradas del 1 al {count}, una vez cada una; vinieron: {got}"
)
MSG_NO_ELEMENTS = "no se devolvió ningún elemento"
MSG_SHEET_NOT_READ = (
    "el elemento «{name}» cita la lámina «{sheet}», que no es una de las que se leen ({read})"
)


class SheetRead(BaseModel):
    """Una lámina según la IA (paso 1)."""

    numero: int = Field(description="Número de la lámina en el orden de las imágenes (desde 1)")
    codigo: str | None = Field(description="Código de la lámina en el membrete, tal como figura")
    titulo: str | None = Field(description="Qué muestra la lámina, en pocas palabras")
    es_unifilar_general: bool = Field(
        description="True si es el diagrama unifilar general de toda la instalación"
    )
    otra_obra: bool = Field(description="True si la lámina dice que es de otra obra o local")
    nota: str | None = Field(default=None, description="Por qué es de otra obra, u otra aclaración")


class SheetsReadout(BaseModel):
    laminas: list[SheetRead]


class ElementsReadout(BaseModel):
    elementos: list[PlanElementRead]


def check_sheets(readout: SheetsReadout, count: int) -> list[str]:
    """Problemas del paso 1: cada lámina aparece una vez, con su número."""
    numbers = sorted(s.numero for s in readout.laminas)
    if numbers != list(range(1, count + 1)):
        return [MSG_SHEET_NUMBERS.format(count=count, got=numbers or "ninguna")]
    return []


def to_sheets(readout: SheetsReadout, archivos: list[str]) -> list[PlanSheet]:
    """Láminas con su archivo (lo pone Python, según el orden de las imágenes)."""
    by_number = {s.numero: s for s in readout.laminas}
    return [
        PlanSheet(
            archivo=archivo,
            codigo=by_number[n].codigo,
            titulo=by_number[n].titulo,
            es_unifilar_general=by_number[n].es_unifilar_general,
            otra_obra=by_number[n].otra_obra,
            nota=by_number[n].nota,
        )
        for n, archivo in enumerate(archivos, start=1)
    ]


def sheet_key(sheet: PlanSheet) -> str:
    """Cómo se cita la lámina en `lamina`: su código, o el archivo si no tiene."""
    return sheet.codigo or sheet.archivo


def check_elements(
    elements: ElementsReadout, sheets: list[PlanSheet], read: list[PlanSheet]
) -> list[str]:
    """Problemas del paso 2: las reglas de D§2.1 y que cada elemento cite una de las
    láminas leídas."""
    if not elements.elementos:
        return [MSG_NO_ELEMENTS]
    readout = prepare_readout(PlanReadout(laminas=sheets, elementos=elements.elementos))
    problems = validate_readout(readout)
    keys = {normalize(sheet_key(s)) for s in read}
    names = ", ".join(sheet_key(s) for s in read)
    problems.extend(
        MSG_SHEET_NOT_READ.format(name=e.nombre_plano, sheet=e.lamina, read=names)
        for e in elements.elementos
        if normalize(e.lamina) not in keys
    )
    return problems
