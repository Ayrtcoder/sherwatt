"""Energía del mes a partir de los contadores acumulados (D§4 paso 7)."""

import pandas as pd

from app.services.ingestion.resample import INTERVAL_HOURS

# Validación del contador contra los intervalos de 15 minutos.
NEGLIGIBLE_POSITIVE_SHARE = 0.01  # integral de max(x, 0) < 1 % de la de |x| → vale
MIN_COUNTER_SHARE = 0.5  # contador < mitad de la integral de max(x, 0) → no confiable

KEYS = ["meter", "mes"]


def _month(ts: pd.Series) -> pd.Series:
    return ts.dt.strftime("%Y-%m")


def counter_energy(frame: pd.DataFrame, column: str) -> pd.DataFrame:
    """Energía por medidor y mes según un contador acumulado.

    Un 0 o un vacío es dato faltante. Se suman las diferencias positivas entre
    lecturas válidas consecutivas; las negativas (reinicio) se ignoran. Cada
    diferencia cuenta en el mes de la lectura posterior.
    Devuelve: meter, mes, energy.
    """
    valid = frame.loc[frame[column].notna() & (frame[column] != 0), ["meter", "ts", column]]
    valid = valid.assign(meter=valid["meter"].astype(str)).sort_values(["meter", "ts"])
    diffs = valid.groupby("meter")[column].diff()
    valid = valid.assign(energy=diffs.where(diffs > 0, 0.0), mes=_month(valid["ts"]))
    return valid.groupby(KEYS, as_index=False)["energy"].sum()


def interval_integrals(consumption: pd.DataFrame, column: str) -> pd.DataFrame:
    """Integral de max(x, 0) y de |x| por medidor y mes (solo intervalos con dato).

    Devuelve: meter, mes, positive, absolute.
    """
    data = consumption.assign(
        meter=consumption["meter"].astype(str),
        mes=_month(consumption["ts"]),
        positive=consumption[column].clip(lower=0) * INTERVAL_HOURS,
        absolute=consumption[column].abs() * INTERVAL_HOURS,
    )
    return data.groupby(KEYS, as_index=False)[["positive", "absolute"]].sum()


def is_counter_reliable(counter: float, positive: float, absolute: float) -> bool:
    """Regla de validación del contador (D§4 paso 7)."""
    if positive < NEGLIGIBLE_POSITIVE_SHARE * absolute:
        return True
    return counter >= MIN_COUNTER_SHARE * positive


def _validated(minutes: pd.DataFrame, consumption: pd.DataFrame, name: str) -> pd.DataFrame:
    counter_column, power_column = {"kwh": ("e_active", "kw"), "kvarh": ("e_reactive", "kvar")}[
        name
    ]
    counter = counter_energy(minutes, counter_column)
    integrals = interval_integrals(consumption, power_column)
    joined = counter.merge(integrals, on=KEYS, how="outer").fillna(
        {"energy": 0.0, "positive": 0.0, "absolute": 0.0}
    )
    reliable = [
        is_counter_reliable(c, p, a)
        for c, p, a in zip(joined["energy"], joined["positive"], joined["absolute"], strict=True)
    ]
    return pd.DataFrame(
        {
            "meter": joined["meter"],
            "mes": joined["mes"],
            name: joined["energy"].where(reliable),
            f"{name}_contador": joined["energy"],
            f"{name}_intervalos": joined["positive"],
        }
    )


def monthly_energy(minutes: pd.DataFrame, consumption: pd.DataFrame) -> pd.DataFrame:
    """Energía activa y reactiva por medidor y mes, ya validada.

    Columnas: meter, mes, kwh, kvarh (NaN = contador no confiable → se guarda
    null), y para revisar la validación: kwh_contador, kvarh_contador,
    kwh_intervalos, kvarh_intervalos (integrales de max(x, 0)).
    """
    active = _validated(minutes, consumption, "kwh")
    reactive = _validated(minutes, consumption, "kvarh")
    result = active.merge(reactive, on=KEYS, how="outer")
    return result.sort_values(KEYS, ignore_index=True)
