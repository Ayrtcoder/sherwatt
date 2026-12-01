"""Unión de los elementos del plano con los medidores del consumo (R3, D§2.1)."""

from collections import defaultdict
from dataclasses import dataclass

from app.services.plan.models import PlanReadout
from app.services.plan.rules import identifiers, words


@dataclass(frozen=True)
class MeterRef:
    """Lo que la unión necesita de un medidor."""

    name: str
    duplicate_of: str | None = None


def _windows(name: str) -> set[str]:
    """Varias palabras seguidas del nombre, juntas ("TD-B 2" → TD, TDB, TDB2…)."""
    parts = words(name)
    return {"".join(parts[i:j]) for i in range(len(parts)) for j in range(i + 1, len(parts) + 1)}


def match_meter(name: str, readout: PlanReadout) -> int | None:
    """Posición del elemento que corresponde al medidor; None si no hay o hay empate."""
    windows = _windows(name)
    best_length = 0
    best: set[int] = set()
    for position, element in enumerate(readout.elementos):
        lengths = [len(ident) for ident in identifiers(element) if ident in windows]
        if not lengths:
            continue
        length = max(lengths)
        if length > best_length:
            best_length, best = length, {position}
        elif length == best_length:
            best.add(position)
    return next(iter(best)) if len(best) == 1 else None


@dataclass(frozen=True)
class Linking:
    """Medidor unido a cada elemento (por posición) y medidores sin unir."""

    meter_by_element: dict[int, str]
    unmatched_meters: list[str]


def link_meters(readout: PlanReadout, meters: list[MeterRef]) -> Linking:
    """Une cada medidor con un elemento (D§2.1).

    Si a un elemento le tocan varios medidores, se usa el que no es duplicado; si
    siguen siendo varios, ninguno.
    """
    candidates: dict[int, list[MeterRef]] = defaultdict(list)
    unmatched: list[str] = []
    for meter in meters:
        position = match_meter(meter.name, readout)
        if position is None:
            unmatched.append(meter.name)
        else:
            candidates[position].append(meter)
    linked: dict[int, str] = {}
    for position, found in candidates.items():
        chosen = found if len(found) == 1 else [m for m in found if m.duplicate_of is None]
        if len(chosen) == 1:
            linked[position] = chosen[0].name
        unmatched.extend(m.name for m in found if len(chosen) != 1 or m is not chosen[0])
    return Linking(meter_by_element=linked, unmatched_meters=sorted(unmatched))
