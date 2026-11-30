"""Orquesta la ingesta del consumo de una sede (D§4). No escribe en la base."""

import logging
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from app.models.enums import PowerUnit
from app.services.ingestion.cleaning import convert_units, detect_units, drop_duplicate_rows
from app.services.ingestion.energy import monthly_energy
from app.services.ingestion.meters import (
    DuplicatePair,
    GroupInfo,
    build_hierarchy,
    find_duplicate_meters,
)
from app.services.ingestion.reader import read_consumption
from app.services.ingestion.resample import to_15min
from app.services.ingestion.schedule import SiteSchedule, compute_schedule

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MeterInfo:
    """Lo que se guardará de cada medidor en la tabla `medidores`."""

    name: str
    board: str
    unit: PowerUnit
    duplicate_of: str | None
    is_general: bool
    parent: str | None  # medidor general de su grupo; None si es general o duplicado
    group_complete: bool  # solo tiene sentido en el general
    mean_kw: float


@dataclass(frozen=True)
class IngestionResult:
    """Resultado de procesar el archivo de consumo de una sede."""

    meters: list[MeterInfo]
    consumption: pd.DataFrame  # meter, ts, kw, kvar, muestras (cada 15 minutos)
    monthly_energy: pd.DataFrame  # meter, mes, kwh, kvarh (+ columnas de validación)
    site_total_kw: pd.Series  # suma de los generales no duplicados, cada 15 minutos
    schedule: SiteSchedule
    groups: list[GroupInfo]
    duplicate_pairs: list[DuplicatePair]
    rows_read: int
    duplicate_rows_removed: int

    def meter(self, name: str) -> MeterInfo:
        """Busca un medidor por nombre."""
        return next(m for m in self.meters if m.name == name)


def _boards(minutes: pd.DataFrame) -> dict[str, str]:
    """Tablero de cada medidor; si aparece en más de uno, el más frecuente."""
    counts = minutes.groupby(["meter", "board"], observed=True).size().reset_index(name="n")
    counts = counts.sort_values(["meter", "n"], ascending=[True, False])
    first = counts.drop_duplicates("meter")
    return {str(m): str(b) for m, b in zip(first["meter"], first["board"], strict=True)}


def site_total(consumption: pd.DataFrame, generals: list[str]) -> pd.Series:
    """Suma de los generales en los intervalos con dato de todos ellos."""
    wide = consumption[consumption["meter"].isin(generals)].pivot(
        index="ts", columns="meter", values="kw"
    )
    return wide.dropna().sum(axis=1).rename("kw")


def ingest(path: str | Path) -> IngestionResult:
    """Lee, limpia y resume el consumo de una sede (D§4 pasos 1 a 7 y horarios)."""
    raw = read_consumption(path)
    minutes, removed = drop_duplicate_rows(raw)
    units = detect_units(minutes)
    minutes = convert_units(minutes, units)
    boards = _boards(minutes)

    consumption = to_15min(minutes)
    duplicate_pairs = find_duplicate_meters(consumption, boards)
    duplicate_of = {pair.duplicate: pair.original for pair in duplicate_pairs}
    groups = build_hierarchy(consumption, boards, set(duplicate_of))
    energy = monthly_energy(minutes, consumption)

    means = consumption.groupby("meter")["kw"].mean()
    generals = {group.general: group for group in groups}
    parent_of = {child: group.general for group in groups for child in group.children}
    meters = [
        MeterInfo(
            name=name,
            board=boards[name],
            unit=units[name],
            duplicate_of=duplicate_of.get(name),
            is_general=name in generals,
            parent=parent_of.get(name),
            group_complete=generals[name].complete if name in generals else False,
            mean_kw=float(means.get(name, float("nan"))),
        )
        for name in sorted(boards)
    ]
    total = site_total(consumption, sorted(generals))
    schedule = compute_schedule(total)
    logger.info(
        "Ingesta lista: %d medidores, %d intervalos de 15 minutos, %d duplicados",
        len(meters),
        len(consumption),
        len(duplicate_pairs),
    )
    return IngestionResult(
        meters=meters,
        consumption=consumption,
        monthly_energy=energy,
        site_total_kw=total,
        schedule=schedule,
        groups=groups,
        duplicate_pairs=duplicate_pairs,
        rows_read=len(raw),
        duplicate_rows_removed=removed,
    )
