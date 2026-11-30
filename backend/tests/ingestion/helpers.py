"""Ayudas para armar archivos de consumo sintéticos con el formato de Zeia."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

HEADER = [
    "Fecha",
    "Hora",
    "Tablero",
    "Punto de Medicion",
    "Dispositivo",
    "Potencia activa total",
    "Potencia reactiva total",
    "Consumo de energía activa hacia adelante",
    "Consumo de energía activa hacia atras",
    "Consumo de energía reactiva hacia adelante",
    "Consumo de energía reactiva hacia atras",
]


@dataclass
class Row:
    ts: datetime
    board: str
    meter: str
    p: float
    q: float = 0.0
    e_active: float = 0.0
    e_reactive: float = 0.0


def frame(rows: Iterable[Row]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Fecha": r.ts.strftime("%Y-%m-%d"),
                "Hora": r.ts.strftime("%H:%M"),
                "Tablero": r.board,
                "Punto de Medicion": r.meter,
                "Dispositivo": "Analizador",
                "Potencia activa total": r.p,
                "Potencia reactiva total": r.q,
                "Consumo de energía activa hacia adelante": r.e_active,
                "Consumo de energía activa hacia atras": 0,
                "Consumo de energía reactiva hacia adelante": r.e_reactive,
                "Consumo de energía reactiva hacia atras": 0,
            }
            for r in rows
        ],
        columns=HEADER,
    )


def write_csv(path: Path, rows: Iterable[Row]) -> Path:
    frame(rows).to_csv(path, index=False)
    return path
