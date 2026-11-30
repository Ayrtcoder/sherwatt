"""Horarios de la sede calculados de los datos (D§4, "Horarios de la sede")."""

from dataclasses import dataclass

import pandas as pd

# Proporción del máximo del perfil horario.
STORE_MIN_SHARE = 0.60
CLOSED_MAX_SHARE = 0.15


@dataclass(frozen=True)
class SiteSchedule:
    """Perfil horario y horarios de tienda y cerrado.

    Las horas son el inicio de cada hora (0–23). Los rangos son (desde, hasta)
    con `hasta` exclusivo y pueden cruzar la medianoche: (23, 8) = 23:00 a 8:00.
    """

    profile_kw: dict[int, float]
    store_hours: tuple[int, ...]
    closed_hours: tuple[int, ...]
    store_ranges: tuple[tuple[int, int], ...]
    closed_ranges: tuple[tuple[int, int], ...]


def hour_ranges(hours: tuple[int, ...]) -> tuple[tuple[int, int], ...]:
    """Agrupa horas en rangos continuos, uniendo el que cruza la medianoche."""
    if not hours:
        return ()
    selected = set(hours)
    if len(selected) == 24:
        return ((0, 24),)
    # Empezar justo después de una hora no seleccionada para no partir un rango.
    start = next(h for h in range(24) if h in selected and (h - 1) % 24 not in selected)
    ranges: list[tuple[int, int]] = []
    current: int | None = None
    for offset in range(24):
        hour = (start + offset) % 24
        if hour in selected and current is None:
            current = hour
        elif hour not in selected and current is not None:
            ranges.append((current, hour))
            current = None
    if current is not None:
        ranges.append((current, start))
    return tuple(sorted(ranges))


def compute_schedule(site_total: pd.Series) -> SiteSchedule:
    """Calcula el horario a partir del consumo total de la sede cada 15 minutos."""
    profile = site_total.groupby(site_total.index.hour).mean()
    peak = float(profile.max())
    store = tuple(int(h) for h, kw in profile.items() if kw >= STORE_MIN_SHARE * peak)
    closed = tuple(int(h) for h, kw in profile.items() if kw < CLOSED_MAX_SHARE * peak)
    return SiteSchedule(
        profile_kw={int(h): float(kw) for h, kw in profile.items()},
        store_hours=store,
        closed_hours=closed,
        store_ranges=hour_ranges(store),
        closed_ranges=hour_ranges(closed),
    )
