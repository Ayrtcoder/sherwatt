"""Del plano leído a los elementos con sus valores (D§2.1).

La IA (o la lectura manual) solo copia cifras. Aquí Python valida la lectura,
elige el valor de cada campo con reglas fijas y decide la certeza.
"""

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass

from app.models.enums import EquipmentCertainty
from app.services.plan.models import (
    Magnitude,
    PlanElement,
    PlanElementRead,
    PlanFigure,
    PlanReadout,
    ReadType,
)

BANK_PREFIX = "BC-"  # código de un banco sin código impreso: BC-<código del padre>

# En qué tipos puede ir cada magnitud (las demás van en cualquier tipo).
ALLOWED_TYPES: dict[Magnitude, set[ReadType]] = {
    Magnitude.KVA: {ReadType.TRANSFORMER, ReadType.BOARD},
    Magnitude.KVAR: {ReadType.CAPACITOR_BANK},
    Magnitude.STEP_KVAR: {ReadType.CAPACITOR_BANK},
}

MSG_DUPLICATE_ID = "El identificador «{ident}» aparece en dos elementos: «{first}» y «{second}»."
MSG_UNKNOWN_PARENT = (
    "El elemento «{name}» se alimenta de «{parent}», que no está en el plano leído."
)
MSG_CYCLE = "El árbol del plano tiene un ciclo: «{name}» termina alimentándose de sí mismo."
MSG_NOT_POSITIVE = "El elemento «{name}» tiene una cifra de {magnitude} que no es mayor que 0."
MSG_BAD_QUANTITY = "El elemento «{name}» tiene una cantidad mal puesta en {magnitude}."
MSG_WRONG_TYPE = "El elemento «{name}» ({tipo}) no puede tener una cifra de {magnitude}."
MSG_UNKNOWN_SHEET = "El elemento «{name}» cita la lámina «{sheet}», que no está en la lectura."

REASON_FIGURES = "el plano da cifras distintas de {magnitude}: {values}"
REASON_FEEDERS = (
    "la carga instalada ({installed}) no es igual a la suma de sus alimentadores ({total})"
)
REASON_ILLEGIBLE = "la lectura del plano no fue clara"


class PlanReadoutError(Exception):
    """La lectura del plano no es coherente; el mensaje está en español."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def normalize(text: str) -> str:
    """Texto sin mayúsculas, tildes, espacios ni signos ("TD-B 2" → "TDB2")."""
    return "".join(words(text))


def words(text: str) -> list[str]:
    """Palabras (secuencias de letras y números) en mayúsculas y sin tildes."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.findall(r"[A-Z0-9]+", plain.upper())


def identifiers(element: PlanElementRead) -> list[str]:
    """Identificadores normalizados del elemento: código, nombre en el plano y alias."""
    raw = [element.codigo, element.nombre_plano, *element.alias]
    result: list[str] = []
    for item in raw:
        if item and (key := normalize(item)) and key not in result:
            result.append(key)
    return result


def name_unnamed_duplicates(readout: PlanReadout) -> PlanReadout:
    """Elementos sin código con el mismo nombre y padres distintos pasan a llamarse
    "<nombre> de <padre>" (D§2.1). Con código o con el mismo padre, no cambia nada."""
    groups: dict[str, list[int]] = defaultdict(list)
    for position, element in enumerate(readout.elementos):
        groups[normalize(element.nombre_plano)].append(position)
    elements = list(readout.elementos)
    for key, positions in groups.items():
        if len(positions) < 2:
            continue
        group = [readout.elementos[p] for p in positions]
        parents = [normalize(e.padre) if e.padre else None for e in group]
        if any(e.codigo for e in group) or None in parents or len(set(parents)) < len(parents):
            continue
        for position, element in zip(positions, group, strict=True):
            elements[position] = element.model_copy(
                update={
                    "nombre_plano": f"{element.nombre_plano} de {element.padre}",
                    "alias": [a for a in element.alias if normalize(a) != key],
                }
            )
    return readout.model_copy(update={"elementos": elements})


def drop_shared_aliases(readout: PlanReadout) -> PlanReadout:
    """Descarta cada alias que aparece en dos o más elementos (como alias, código o
    nombre de otro). Códigos y nombres no se tocan (D§2.1)."""
    owners: dict[str, set[int]] = defaultdict(set)
    for position, element in enumerate(readout.elementos):
        for ident in identifiers(element):
            owners[ident].add(position)
    elements = []
    for element in readout.elementos:
        kept = [a for a in element.alias if len(owners.get(normalize(a), set())) < 2]
        if kept != element.alias:
            element = element.model_copy(update={"alias": kept})
        elements.append(element)
    return readout.model_copy(update={"elementos": elements})


def prepare_readout(readout: PlanReadout) -> PlanReadout:
    """Ajustes de Python a la lectura de la IA antes de validarla (D§2.1)."""
    return merge_equal_steps(drop_shared_aliases(name_unnamed_duplicates(readout)))


def merge_equal_steps(readout: PlanReadout) -> PlanReadout:
    """Junta los escalones de un banco que tienen el mismo valor, sumando su cantidad
    (D§2.1). Escalones de distinto valor no se juntan."""
    elements = []
    for element in readout.elementos:
        position: dict[float, int] = {}  # valor del escalón → su lugar en `figures`
        figures: list[PlanFigure] = []
        for figure in element.cifras:
            key = round(figure.valor, 2)
            if figure.magnitud != Magnitude.STEP_KVAR or key not in position:
                if figure.magnitud == Magnitude.STEP_KVAR:
                    position[key] = len(figures)
                figures.append(figure)
                continue
            first = figures[position[key]]
            places = first.donde.split(" + ")
            if figure.donde not in places:
                places.append(figure.donde)
            figures[position[key]] = first.model_copy(
                update={
                    "cantidad": (first.cantidad or 1) + (figure.cantidad or 1),
                    "donde": " + ".join(places),
                }
            )
        elements.append(element.model_copy(update={"cifras": figures}))
    return readout.model_copy(update={"elementos": elements})


def _fmt(value: float) -> str:
    return f"{value:g}"


def _index(readout: PlanReadout) -> tuple[dict[str, int], list[str]]:
    """Posición de cada elemento por identificador, y los identificadores repetidos."""
    index: dict[str, int] = {}
    problems: list[str] = []
    for position, element in enumerate(readout.elementos):
        for ident in identifiers(element):
            if ident in index and index[ident] != position:
                first = readout.elementos[index[ident]].nombre_plano
                problems.append(
                    MSG_DUPLICATE_ID.format(ident=ident, first=first, second=element.nombre_plano)
                )
            else:
                index[ident] = position
    return index, problems


def _figure_problems(element: PlanElementRead) -> list[str]:
    problems: list[str] = []
    for figure in element.cifras:
        magnitude = figure.magnitud.value
        if figure.valor <= 0:
            problems.append(MSG_NOT_POSITIVE.format(name=element.nombre_plano, magnitude=magnitude))
        is_step = figure.magnitud == Magnitude.STEP_KVAR
        if (is_step and (figure.cantidad is None or figure.cantidad < 1)) or (
            not is_step and figure.cantidad is not None
        ):
            problems.append(MSG_BAD_QUANTITY.format(name=element.nombre_plano, magnitude=magnitude))
        allowed = ALLOWED_TYPES.get(figure.magnitud)
        if allowed is not None and element.tipo not in allowed:
            problems.append(
                MSG_WRONG_TYPE.format(
                    name=element.nombre_plano, tipo=element.tipo.value, magnitude=magnitude
                )
            )
    return problems


def validate_readout(readout: PlanReadout) -> list[str]:
    """Problemas de la lectura (vacía si es coherente), en frases cortas."""
    index, problems = _index(readout)
    # Una lámina se cita por su código; si no tiene, por su archivo.
    sheets = {normalize(s.codigo or s.archivo) for s in readout.laminas}
    parents: dict[int, int] = {}
    for position, element in enumerate(readout.elementos):
        for parent in [element.padre, *element.otros_padres]:
            if parent is None:
                continue
            target = index.get(normalize(parent))
            if target is None:
                problems.append(MSG_UNKNOWN_PARENT.format(name=element.nombre_plano, parent=parent))
            elif parent == element.padre:
                parents[position] = target
        problems.extend(_figure_problems(element))
        if normalize(element.lamina) not in sheets:
            problems.append(
                MSG_UNKNOWN_SHEET.format(name=element.nombre_plano, sheet=element.lamina)
            )
    for start in parents:
        seen = {start}
        current = parents.get(start)
        while current is not None:
            if current in seen:
                problems.append(MSG_CYCLE.format(name=readout.elementos[start].nombre_plano))
                break
            seen.add(current)
            current = parents.get(current)
    return problems


# --- Cálculos -------------------------------------------------------------------------


def _values(element: PlanElementRead, magnitude: Magnitude) -> list[float]:
    return [f.valor for f in element.cifras if f.magnitud == magnitude]


def _lowest(element: PlanElementRead, magnitude: Magnitude) -> float | None:
    values = _values(element, magnitude)
    return min(values) if values else None


@dataclass(frozen=True)
class BankCapacity:
    """Capacidad de un banco de condensadores (regla de D§6)."""

    kvar: float  # la menor de sus cifras
    conflicting: bool  # el plano da cifras distintas
    figures: list[PlanFigure]  # todas sus cifras de kVAR, tal como se leyeron
    steps_kvar: float | None  # suma de los escalones (cantidad × valor)


def bank_capacity(element: PlanElementRead) -> BankCapacity | None:
    """Capacidad del banco: la suma de sus escalones y sus cifras de kVAR; la menor.

    None si el plano no trae ninguna cifra de kVAR.
    """
    steps = [f for f in element.cifras if f.magnitud == Magnitude.STEP_KVAR]
    titles = _values(element, Magnitude.KVAR)
    steps_kvar = round(sum((f.cantidad or 1) * f.valor for f in steps), 2) if steps else None
    candidates = [round(v, 2) for v in titles] + ([steps_kvar] if steps_kvar is not None else [])
    if not candidates:
        return None
    figures = [f for f in element.cifras if f.magnitud in (Magnitude.KVAR, Magnitude.STEP_KVAR)]
    return BankCapacity(
        kvar=min(candidates),
        conflicting=len(set(candidates)) > 1,
        figures=figures,
        steps_kvar=steps_kvar,
    )


class _Tree:
    """Árbol de la lectura ya validada."""

    def __init__(self, readout: PlanReadout) -> None:
        self.elements = readout.elementos
        self.index, _ = _index(readout)
        self.children: dict[int, list[int]] = defaultdict(list)
        for position, element in enumerate(self.elements):
            if element.padre is not None:
                self.children[self.index[normalize(element.padre)]].append(position)
        self._feeder: dict[int, float | None] = {}

    def position(self, ident: str) -> int:
        return self.index[normalize(ident)]

    def feeder_kw(self, position: int) -> float | None:
        """Potencia de alimentador (D§2.1)."""
        if position in self._feeder:
            return self._feeder[position]
        element = self.elements[position]
        own = _lowest(element, Magnitude.POWER_KW)
        if own is not None:
            value: float | None = own
        elif _values(element, Magnitude.INSTALLED_KW) or _values(element, Magnitude.MAX_DEMAND_KW):
            value = None
        else:
            parts = [self.feeder_kw(child) for child in self.children[position]]
            known = [p for p in parts if p is not None]
            value = round(sum(known), 2) if known else None
        self._feeder[position] = value
        return value

    def children_feeder_kw(self, position: int) -> float | None:
        parts = [self.feeder_kw(child) for child in self.children[position]]
        known = [p for p in parts if p is not None]
        return round(sum(known), 2) if known else None

    def code(self, position: int) -> str:
        element = self.elements[position]
        if element.codigo:
            return element.codigo
        if element.tipo == ReadType.CAPACITOR_BANK and element.padre is not None:
            parent = self.code(self.position(element.padre))
            return f"{BANK_PREFIX}{parent}"
        return element.nombre_plano


def _conflicts(element: PlanElementRead) -> list[str]:
    """Motivos por cifras distintas de una misma magnitud."""
    reasons: list[str] = []
    for magnitude in Magnitude:
        if magnitude in (Magnitude.KVAR, Magnitude.STEP_KVAR):
            continue
        values = sorted({round(v, 2) for v in _values(element, magnitude)})
        if len(values) > 1:
            reasons.append(
                REASON_FIGURES.format(
                    magnitude=magnitude.value, values=" / ".join(_fmt(v) for v in values)
                )
            )
    if element.tipo == ReadType.CAPACITOR_BANK:
        capacity = bank_capacity(element)
        if capacity is not None and capacity.conflicting:
            values = sorted(
                {round(v, 2) for v in _values(element, Magnitude.KVAR)}
                | ({capacity.steps_kvar} if capacity.steps_kvar is not None else set())
            )
            reasons.append(
                REASON_FIGURES.format(
                    magnitude=Magnitude.KVAR.value, values=" / ".join(_fmt(v) for v in values)
                )
            )
    return reasons


def compute_elements(readout: PlanReadout) -> list[PlanElement]:
    """Valores de cada elemento según D§2.1. Lanza PlanReadoutError si la lectura
    no es coherente."""
    problems = validate_readout(readout)
    if problems:
        raise PlanReadoutError(problems)
    tree = _Tree(readout)
    result: list[PlanElement] = []
    for position, element in enumerate(readout.elementos):
        reasons = _conflicts(element)
        installed = _lowest(element, Magnitude.INSTALLED_KW)
        feeders = tree.children_feeder_kw(position)
        if installed is not None and feeders is not None and round(installed, 2) != feeders:
            reasons.append(REASON_FEEDERS.format(installed=_fmt(installed), total=_fmt(feeders)))
        if not element.legible:
            reasons.append(REASON_ILLEGIBLE)

        power: float | None = None
        kva: float | None = None
        kvar: float | None = None
        if element.tipo == ReadType.TRANSFORMER:
            kva = _lowest(element, Magnitude.KVA)
        elif element.tipo == ReadType.CAPACITOR_BANK:
            capacity = bank_capacity(element)
            kvar = capacity.kvar if capacity else None
        else:
            power = _lowest(element, Magnitude.MAX_DEMAND_KW)
            if power is None:
                power = installed
            if power is None:
                power = tree.feeder_kw(position)

        result.append(
            PlanElement(
                codigo=tree.code(position),
                nombre=element.nombre,
                area=element.area,
                tipo=element.tipo,
                padre=tree.code(tree.position(element.padre)) if element.padre else None,
                otros_padres=[tree.code(tree.position(p)) for p in element.otros_padres],
                potencia_diseno_kw=power,
                capacidad_kva=kva,
                capacidad_kvar=kvar,
                certeza=EquipmentCertainty.TO_CONFIRM if reasons else EquipmentCertainty.CONFIRMED,
                motivos=reasons,
                medidor=None,
                lamina=element.lamina,
            )
        )
    return result
