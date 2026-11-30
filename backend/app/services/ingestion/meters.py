"""Medidores duplicados y jerarquía por tablero (D§4 pasos 4 y 5)."""

import itertools
import logging
from dataclasses import dataclass

import pandas as pd

logger = logging.getLogger(__name__)

# D§4 paso 4: mismo circuito si la correlación es ≥ 0,99 y la diferencia media < 10 %.
DUPLICATE_MIN_CORRELATION = 0.99
DUPLICATE_MAX_MEAN_DIFF = 0.10
# D§4 paso 5: grupo completo si los hijos suman lo mismo que el general (± 5 %).
COMPLETE_GROUP_TOLERANCE = 0.05


@dataclass(frozen=True)
class DuplicatePair:
    """Un medidor que mide el mismo circuito que otro."""

    duplicate: str
    original: str
    correlation: float
    mean_diff: float  # promedio de |a − b| ÷ promedio del medidor mayor


@dataclass(frozen=True)
class GroupInfo:
    """Jerarquía de un tablero: el medidor general y sus hijos."""

    board: str
    general: str
    children: tuple[str, ...]
    children_ratio: float | None  # suma de hijos ÷ general; None si no hay hijos
    complete: bool


def _wide_kw(consumption: pd.DataFrame) -> pd.DataFrame:
    """Potencia cada 15 minutos con una columna por medidor."""
    return consumption.pivot(index="ts", columns="meter", values="kw")


def find_duplicate_meters(consumption: pd.DataFrame, boards: dict[str, str]) -> list[DuplicatePair]:
    """Busca pares de medidores de distinto tablero que miden el mismo circuito.

    Correlación y diferencia media se calculan solo en los intervalos con dato
    de los dos. El de menor promedio queda como duplicado del otro.
    """
    wide = _wide_kw(consumption)
    pairs: list[DuplicatePair] = []
    for first, second in itertools.combinations(sorted(wide.columns), 2):
        if boards[first] == boards[second]:
            continue
        common = wide[[first, second]].dropna()
        if len(common) < 2:
            continue
        a, b = common[first], common[second]
        if a.std() == 0 or b.std() == 0:
            continue
        correlation = float(a.corr(b))
        mean_a, mean_b = float(a.mean()), float(b.mean())
        larger_mean = max(mean_a, mean_b)
        if larger_mean <= 0:
            continue
        mean_diff = float((a - b).abs().mean()) / larger_mean
        if correlation >= DUPLICATE_MIN_CORRELATION and mean_diff < DUPLICATE_MAX_MEAN_DIFF:
            duplicate, original = (first, second) if mean_a < mean_b else (second, first)
            pairs.append(DuplicatePair(duplicate, original, correlation, mean_diff))
    return _resolve_chains(pairs)


def _resolve_chains(pairs: list[DuplicatePair]) -> list[DuplicatePair]:
    """Un medidor es duplicado de uno solo, y siempre de uno que no es duplicado."""
    chosen: dict[str, DuplicatePair] = {}
    for pair in sorted(pairs, key=lambda p: (-p.correlation, p.duplicate)):
        chosen.setdefault(pair.duplicate, pair)
    resolved: list[DuplicatePair] = []
    for pair in chosen.values():
        original = pair.original
        seen = {pair.duplicate}
        while original in chosen and original not in seen:
            seen.add(original)
            original = chosen[original].original
        resolved.append(DuplicatePair(pair.duplicate, original, pair.correlation, pair.mean_diff))
    for pair in resolved:
        logger.info(
            "Medidor duplicado: %s mide lo mismo que %s (correlación %.3f)",
            pair.duplicate,
            pair.original,
            pair.correlation,
        )
    return sorted(resolved, key=lambda p: p.duplicate)


def build_hierarchy(
    consumption: pd.DataFrame, boards: dict[str, str], duplicates: set[str]
) -> list[GroupInfo]:
    """En cada tablero, sin duplicados, el medidor de mayor promedio es el general.

    La suma de los hijos se compara con el general en los intervalos con dato de
    todos los medidores del grupo.
    """
    wide = _wide_kw(consumption)
    means = wide.mean()
    groups: list[GroupInfo] = []
    for board in sorted(set(boards.values())):
        members = sorted(m for m, b in boards.items() if b == board and m not in duplicates)
        if not members:
            continue
        general = max(members, key=lambda m: (means.get(m, float("-inf")), m))
        children = tuple(m for m in members if m != general)
        ratio: float | None = None
        if children:
            common = wide[list(members)].dropna()
            general_mean = float(common[general].mean()) if len(common) else 0.0
            if general_mean > 0:
                ratio = float(common[list(children)].sum(axis=1).mean()) / general_mean
        complete = ratio is not None and abs(ratio - 1) < COMPLETE_GROUP_TOLERANCE
        groups.append(GroupInfo(board, general, children, ratio, complete))
    return groups
