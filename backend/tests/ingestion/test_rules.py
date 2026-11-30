"""Pruebas de cada regla de limpieza con datos sintéticos (D§4)."""

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from app.models.enums import PowerUnit
from app.services.ingestion.cleaning import convert_units, detect_units, drop_duplicate_rows
from app.services.ingestion.energy import counter_energy, is_counter_reliable, monthly_energy
from app.services.ingestion.meters import build_hierarchy, find_duplicate_meters
from app.services.ingestion.resample import to_15min
from app.services.ingestion.schedule import compute_schedule, hour_ranges

T0 = datetime(2026, 4, 1, 10, 0)


def consumption_frame(series: dict[str, list[float]], start: datetime = T0) -> pd.DataFrame:
    """Potencia cada 15 minutos por medidor (NaN = intervalo sin dato)."""
    rows = []
    for meter, values in series.items():
        for i, value in enumerate(values):
            if not np.isnan(value):
                ts = pd.Timestamp(start) + pd.Timedelta(minutes=15 * i)
                rows.append({"meter": meter, "ts": ts, "kw": value, "kvar": 0.0, "muestras": 15})
    return pd.DataFrame(rows)


# --- Paso 2: filas repetidas ---------------------------------------------------


def test_duplicate_rows_keep_first() -> None:
    data = pd.DataFrame(
        {
            "meter": ["A", "A", "A", "B"],
            "ts": pd.to_datetime([T0, T0, datetime(2026, 4, 1, 10, 1), T0]),
            "p": [1.0, 99.0, 2.0, 3.0],
        }
    )
    clean, removed = drop_duplicate_rows(data)
    assert removed == 1
    assert clean["p"].tolist() == [1.0, 2.0, 3.0]


# --- Paso 3: unidades ----------------------------------------------------------


def test_units_mw_below_five_kw_otherwise() -> None:
    data = pd.DataFrame(
        {
            "meter": pd.Categorical(["mw", "mw", "kw", "kw"]),
            "p": [0.12, 4.99, 5.0, 40.0],
            "q": [30.0, 40.0, 2000.0, 3000.0],
        }
    )
    units = detect_units(data)
    assert units == {"mw": PowerUnit.MW, "kw": PowerUnit.KW}
    converted = convert_units(data, units)
    assert converted["kw"].tolist() == pytest.approx([120.0, 4990.0, 5.0, 40.0])
    # MW: la reactiva ya viene en kVAr. kW: viene en VAr → ÷1000.
    assert converted["kvar"].tolist() == pytest.approx([30.0, 40.0, 2.0, 3.0])


# --- Paso 6: 15 minutos --------------------------------------------------------


def test_15min_average_counts_minutes_and_does_not_fill() -> None:
    times = [T0 + pd.Timedelta(minutes=m) for m in (0, 1, 2, 31)]
    data = pd.DataFrame(
        {
            "meter": pd.Categorical(["A"] * 4),
            "ts": times,
            "kw": [10.0, 20.0, 30.0, 50.0],
            "kvar": [1.0, 2.0, 3.0, 5.0],
        }
    )
    result = to_15min(data)
    assert result["ts"].tolist() == [pd.Timestamp(T0), pd.Timestamp(T0) + pd.Timedelta("30min")]
    assert result["kw"].tolist() == [20.0, 50.0]
    assert result["muestras"].tolist() == [3, 1]


# --- Paso 4: medidores duplicados ----------------------------------------------

BASE = [10.0, 30.0, 20.0, 50.0, 40.0, 60.0, 15.0, 35.0]


def test_same_circuit_on_other_board_is_duplicate() -> None:
    copy = [v * 0.97 for v in BASE]
    pairs = find_duplicate_meters(
        consumption_frame({"grande": BASE, "copia": copy}), {"grande": "T1", "copia": "T2"}
    )
    assert len(pairs) == 1
    assert (pairs[0].duplicate, pairs[0].original) == ("copia", "grande")
    assert pairs[0].correlation >= 0.99
    assert pairs[0].mean_diff == pytest.approx(0.03)


def test_same_board_is_never_duplicate() -> None:
    copy = [v * 0.97 for v in BASE]
    pairs = find_duplicate_meters(
        consumption_frame({"grande": BASE, "copia": copy}), {"grande": "T1", "copia": "T1"}
    )
    assert pairs == []


def test_mean_difference_of_ten_percent_or_more_is_not_duplicate() -> None:
    copy = [v * 0.90 for v in BASE]  # diferencia media = 10 % exacto
    pairs = find_duplicate_meters(
        consumption_frame({"grande": BASE, "copia": copy}), {"grande": "T1", "copia": "T2"}
    )
    assert pairs == []


def test_low_correlation_is_not_duplicate() -> None:
    other = list(reversed(BASE))
    pairs = find_duplicate_meters(
        consumption_frame({"a": BASE, "b": other}), {"a": "T1", "b": "T2"}
    )
    assert pairs == []


def test_duplicate_uses_only_common_intervals() -> None:
    copy = [v * 0.98 for v in BASE] + [500.0, 900.0]
    original = BASE + [np.nan, np.nan]
    pairs = find_duplicate_meters(
        consumption_frame({"grande": original, "copia": copy}), {"grande": "T1", "copia": "T2"}
    )
    assert len(pairs) == 1


# --- Paso 5: jerarquía ---------------------------------------------------------


def test_general_is_largest_and_group_complete_within_five_percent() -> None:
    data = consumption_frame({"G": [100.0, 100.0], "h1": [60.0, 60.0], "h2": [37.0, 37.0]})
    [group] = build_hierarchy(data, {"G": "T", "h1": "T", "h2": "T"}, set())
    assert group.general == "G"
    assert group.children == ("h1", "h2")
    assert group.children_ratio == pytest.approx(0.97)
    assert group.complete


def test_children_above_105_percent_is_not_complete() -> None:
    data = consumption_frame({"G": [100.0, 100.0], "h1": [60.0, 60.0], "h2": [48.0, 48.0]})
    [group] = build_hierarchy(data, {"G": "T", "h1": "T", "h2": "T"}, set())
    assert group.children_ratio == pytest.approx(1.08)
    assert not group.complete


def test_duplicates_are_left_out_of_the_group() -> None:
    data = consumption_frame({"dup": [500.0, 500.0], "G": [10.0, 10.0]})
    [group] = build_hierarchy(data, {"dup": "T", "G": "T"}, {"dup"})
    assert group.general == "G"
    assert group.children == ()


def test_group_without_children_is_not_complete() -> None:
    [group] = build_hierarchy(consumption_frame({"solo": [0.0, 0.0]}), {"solo": "T"}, set())
    assert group.general == "solo"
    assert group.children_ratio is None
    assert not group.complete


# --- Horarios ------------------------------------------------------------------


def test_hour_ranges_join_across_midnight() -> None:
    assert hour_ranges((0, 1, 2, 22, 23)) == ((22, 3),)
    assert hour_ranges((9, 10, 11, 14, 15)) == ((9, 12), (14, 16))
    assert hour_ranges(()) == ()
    assert hour_ranges(tuple(range(24))) == ((0, 24),)


def test_schedule_uses_shares_of_profile_peak() -> None:
    index = pd.date_range("2026-04-01", periods=24 * 4 * 2, freq="15min")
    by_hour = {h: 10.0 for h in range(24)}  # 10 % del máximo → cerrado
    by_hour.update({h: 100.0 for h in range(9, 21)})  # tienda
    by_hour.update({8: 30.0, 21: 59.0, 22: 15.0})  # ni tienda ni cerrado
    total = pd.Series([by_hour[ts.hour] for ts in index], index=index)
    schedule = compute_schedule(total)
    assert schedule.store_ranges == ((9, 21),)
    assert schedule.closed_ranges == ((23, 8),)
    assert 22 not in schedule.closed_hours  # 15 % no es "menor que 15 %"


# --- Paso 7: contadores --------------------------------------------------------


def test_counter_sums_positive_steps_skips_zero_and_reset() -> None:
    data = pd.DataFrame(
        {
            "meter": ["A"] * 6,
            "ts": pd.to_datetime(
                [
                    "2026-04-30 23:58",
                    "2026-04-30 23:59",
                    "2026-05-01 00:00",  # 0 = dato faltante
                    "2026-05-01 00:01",
                    "2026-05-01 00:02",  # reinicio
                    "2026-05-01 00:03",
                ]
            ),
            "e": [100.0, 101.0, 0.0, 103.0, 5.0, 7.0],
        }
    )
    energy = counter_energy(data, "e").set_index(["meter", "mes"])["energy"]
    # Abril: 101 − 100. Mayo: 103 − 101 (cuenta en el mes de la lectura posterior) + 7 − 5.
    assert energy[("A", "2026-04")] == pytest.approx(1.0)
    assert energy[("A", "2026-05")] == pytest.approx(4.0)


@pytest.mark.parametrize(
    ("counter", "positive", "absolute", "reliable"),
    [
        (0.1, 0.5, 100.0, True),  # casi no hubo reactiva inductiva: vale aunque dé casi 0
        (60.0, 100.0, 120.0, True),  # contador ≥ mitad de la integral
        (49.0, 100.0, 120.0, False),  # contador < mitad → no confiable
        (0.0, 0.0, 0.0, True),  # sin consumo
    ],
)
def test_counter_reliability_rule(
    counter: float, positive: float, absolute: float, reliable: bool
) -> None:
    assert is_counter_reliable(counter, positive, absolute) is reliable


def test_monthly_energy_marks_unreliable_counter_as_missing() -> None:
    times = pd.date_range("2026-04-01 10:00", periods=60, freq="1min")
    minutes = pd.DataFrame(
        {
            "meter": pd.Categorical(["A"] * 60),
            "ts": times,
            "kw": [100.0] * 60,
            "kvar": [40.0] * 60,
            # Activa: sube 100 kWh en la hora (bien). Reactiva: casi no sube (mal).
            "e_active": [1000 + 100 * i / 59 for i in range(60)],
            "e_reactive": [500 + 0.01 * i for i in range(60)],
        }
    )
    energy = monthly_energy(minutes, to_15min(minutes))
    row = energy.iloc[0]
    assert row["kwh"] == pytest.approx(100.0)
    assert row["kwh_intervalos"] == pytest.approx(100.0)
    assert np.isnan(row["kvarh"])
    assert row["kvarh_contador"] == pytest.approx(0.59)
