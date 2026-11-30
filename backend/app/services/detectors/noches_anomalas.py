"""Noches con mucho más consumo de lo normal (D§6, CA7.3)."""

import pandas as pd

from app.config import IGV
from app.models.enums import FindingCertainty, Screen, Urgency
from app.services.detectors.base import ActionData, HallazgoData, SedeContext, month_name

MIN_DATA_SHARE = 0.85  # la noche necesita al menos 85 % de intervalos con dato
ANOMALY_FACTOR = 2.0  # anómala si supera el doble de la mediana
BEST_QUANTILE = 0.10  # "las mejores noches": percentil 10
SAVINGS_MONTHS = 3  # el ahorro se promedia en los últimos 3 meses
GOOD_NIGHT_MAX_KW = 10.0  # para el porcentaje de noches buenas por mes
INTERVALS_PER_HOUR = 4
MONTHS_PER_YEAR = 12


def _closed_range(ctx: SedeContext) -> tuple[int, int] | None:
    """El tramo cerrado más largo (puede cruzar la medianoche)."""
    ranges = ctx.schedule.closed_ranges
    if not ranges:
        return None
    return max(ranges, key=lambda r: ((r[1] - r[0]) % 24 or 24, -r[0]))


def nightly_averages(ctx: SedeContext) -> tuple[pd.DataFrame, int] | None:
    """Promedio y cantidad de intervalos de cada noche; la noche es del día en que empieza."""
    closed = _closed_range(ctx)
    if closed is None:
        return None
    start, end = closed
    hours = (end - start) % 24 or 24
    in_range = [(start + h) % 24 for h in range(hours)]
    total = ctx.site_total_kw
    night = total[total.index.hour.isin(in_range)]
    # Si el tramo cruza la medianoche, lo de antes de `start` es de la noche anterior.
    crosses = start + hours > 24
    shift = (night.index.hour < start) & crosses
    night_date = (night.index - pd.to_timedelta(shift.astype(int), unit="D")).normalize()
    nights = night.groupby(night_date).agg(["mean", "count"])
    nights.index.name = "noche"
    return nights, hours


class NochesAnomalas:
    id = "noches_anomalas"
    pantalla = Screen.FAULTS

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        computed = nightly_averages(ctx)
        if computed is None:
            return []
        nights, hours = computed
        valid = nights[nights["count"] >= MIN_DATA_SHARE * hours * INTERVALS_PER_HOUR]["mean"]
        if valid.empty:
            return []
        median = float(valid.median())
        best = float(valid.quantile(BEST_QUANTILE))
        anomalous = valid[valid > ANOMALY_FACTOR * median]
        if anomalous.empty:
            return []

        months = valid.index.strftime("%Y-%m")
        excess_kwh = ((valid - best).clip(lower=0) * hours).groupby(months).sum()
        last_months = sorted(excess_kwh.index)[-SAVINGS_MONTHS:]
        good_share = (valid <= GOOD_NIGHT_MAX_KW).groupby(months).mean() * 100
        recent = valid[months.isin(last_months)]
        recent_good = float((recent <= GOOD_NIGHT_MAX_KW).mean())

        price = ctx.bills[-1].precio_energia_usd_mwh if ctx.bills else None
        soles_per_kwh = None if price is None else price / 1000 * ctx.exchange_rate * (1 + IGV)
        savings_by_month = (
            {}
            if soles_per_kwh is None
            else {m: float(v * soles_per_kwh) for m, v in excess_kwh.items()}
        )
        soles = (
            None
            if soles_per_kwh is None
            else sum(savings_by_month[m] for m in last_months) / len(last_months)
        )
        worst = valid.idxmax()

        if recent_good > 0:
            share_text = f"ya pasa en 1 de cada {round(1 / recent_good)} noches"
        else:
            share_text = "todavía no pasa en ninguna noche"
        note = (
            "El ahorro es el máximo posible: supone que cada noche quede como las mejores "
            f"(unos {best:.0f} kW). Desde {month_name(last_months[0])} {share_text}."
        )
        evidence = {
            "tipo": "serie",
            "titulo": "Cuánta electricidad usas a la vez cada noche, con la tienda cerrada",
            "unidad": "kW",
            "series": [
                {
                    "nombre": "Promedio de la noche",
                    "puntos": [{"x": str(d.date()), "y": float(v)} for d, v in valid.items()],
                },
                {
                    "nombre": "Noche típica",
                    "puntos": [{"x": str(d.date()), "y": median} for d in valid.index],
                },
                {
                    "nombre": "Las mejores noches",
                    "puntos": [{"x": str(d.date()), "y": best} for d in valid.index],
                },
            ],
            "fuente": f"Consumo de Zeia, horario cerrado ({len(valid)} noches)",
        }
        return [
            HallazgoData(
                detector=self.id,
                pantalla=self.pantalla,
                soles_mes=soles,
                certeza=FindingCertainty.CONFIRMED,
                nota_certeza=note,
                evidencia=evidence,
                datos={
                    "horario_cerrado": [_closed_range(ctx)],
                    "noches_totales": len(nights),
                    "noches_validas": len(valid),
                    "mediana_kw": median,
                    "percentil_10_kw": best,
                    "noches_anomalas": [
                        {"noche": str(d.date()), "kw": float(v)} for d, v in anomalous.items()
                    ],
                    "cantidad_anomalas": len(anomalous),
                    "peor_noche": {"noche": str(worst.date()), "kw": float(valid[worst])},
                    "precio_usd_mwh": price,
                    "ahorro_por_mes": savings_by_month,
                    "meses_ahorro": last_months,
                    "porcentaje_noches_buenas_por_mes": {
                        m: float(v) for m, v in good_share.items()
                    },
                    "umbral_noche_buena_kw": GOOD_NIGHT_MAX_KW,
                },
                accion=ActionData(
                    urgencia=Urgency.NOW,
                    que_hacer="Revisa qué queda prendido con la tienda cerrada",
                    quien="Mantenimiento",
                    ahorro_soles_anio=None if soles is None else soles * MONTHS_PER_YEAR,
                ),
            )
        ]
