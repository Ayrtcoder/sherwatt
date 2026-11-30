"""Promedios cada 15 minutos (D§4 paso 6)."""

import pandas as pd

INTERVAL = "15min"
INTERVAL_HOURS = 0.25


def to_15min(frame: pd.DataFrame) -> pd.DataFrame:
    """Promedia la potencia por medidor en intervalos de 15 minutos.

    `ts` es el inicio del intervalo. `muestras` = minutos con dato de potencia
    activa. Los intervalos sin ningún dato no aparecen: no se rellenan.
    """
    data = frame.assign(ts=frame["ts"].dt.floor(INTERVAL))
    grouped = data.groupby(["meter", "ts"], observed=True)
    result = grouped.agg(kw=("kw", "mean"), kvar=("kvar", "mean"), muestras=("kw", "count"))
    result = result[result["muestras"] > 0].reset_index()
    result["meter"] = result["meter"].astype(str)
    result["muestras"] = result["muestras"].astype(int)
    return result.sort_values(["meter", "ts"], ignore_index=True)
