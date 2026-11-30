"""Limpieza del consumo minuto a minuto: filas repetidas y unidades (D§4 pasos 2 y 3)."""

import logging

import pandas as pd

from app.models.enums import PowerUnit

logger = logging.getLogger(__name__)

# D§4 paso 3: si la potencia activa máxima de un medidor es menor que esto, viene en MW.
MW_MAX_THRESHOLD = 5.0


def drop_duplicate_rows(frame: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Elimina filas con el mismo medidor y la misma hora; se queda con la primera."""
    duplicated = frame.duplicated(subset=["meter", "ts"], keep="first")
    removed = int(duplicated.sum())
    if removed:
        logger.info("Filas repetidas eliminadas: %d", removed)
    return frame.loc[~duplicated].reset_index(drop=True), removed


def detect_units(frame: pd.DataFrame) -> dict[str, PowerUnit]:
    """Unidad de la potencia de cada medidor: MW si su máximo es menor que 5."""
    maxima = frame.groupby("meter", observed=True)["p"].max()
    return {
        str(meter): PowerUnit.MW if pd.isna(value) or value < MW_MAX_THRESHOLD else PowerUnit.KW
        for meter, value in maxima.items()
    }


def convert_units(frame: pd.DataFrame, units: dict[str, PowerUnit]) -> pd.DataFrame:
    """Pasa todo a kW y kVAr.

    Medidores en MW: potencia activa ×1000; la reactiva ya viene en kVAr.
    Medidores en kW: la reactiva viene en VAr → ÷1000.
    Los contadores de energía ya vienen en kWh y kVArh y no cambian.
    """
    result = frame.copy()
    in_mw = result["meter"].astype(str).map(lambda meter: units[meter] == PowerUnit.MW)
    result["p"] = result["p"].where(~in_mw, result["p"] * 1000)
    result["q"] = result["q"].where(in_mw, result["q"] / 1000)
    return result.rename(columns={"p": "kw", "q": "kvar"})
