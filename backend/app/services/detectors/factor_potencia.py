"""Equipos que desperdician electricidad: factor de potencia bajo (D§6)."""

import math

from app.models.enums import FindingCertainty, Screen
from app.services.detectors.base import HallazgoData, SedeContext

MIN_MEAN_KW = 1.0  # solo medidores con promedio ≥ 1 kW en horario de tienda
THRESHOLD = 0.90  # hallazgo si el factor de potencia es menor
FINE_DETECTOR = "banco_condensadores"  # la multa la muestra ese hallazgo (B10)


class FactorPotencia:
    id = "factor_potencia"
    pantalla = Screen.MONEY

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        store_hours = set(ctx.schedule.store_hours)
        if not store_hours:
            return []
        in_store = ctx.kw_wide.index.hour.isin(store_hours)
        meters = []
        for meter in ctx.non_duplicate_meters:
            if meter not in ctx.kw_wide.columns:
                continue
            p = float(ctx.kw_wide.loc[in_store, meter].mean())
            q = float(ctx.kvar_wide.loc[in_store, meter].mean())
            if math.isnan(p) or math.isnan(q) or p < MIN_MEAN_KW:
                continue
            meters.append(
                {"medidor": meter, "p_kw": p, "q_kvar": q, "factor_potencia": p / math.hypot(p, q)}
            )
        low = sorted(
            (m for m in meters if m["factor_potencia"] < THRESHOLD),
            key=lambda m: m["factor_potencia"],
        )
        if not low:
            return []
        evidence = {
            "tipo": "barras",
            "titulo": "Qué tan bien aprovecha la electricidad cada equipo (1 = sin desperdicio)",
            "unidad": "factor de potencia",
            "series": [
                {
                    "nombre": "En horario de tienda",
                    "puntos": [{"x": m["medidor"], "y": m["factor_potencia"]} for m in low],
                },
                {
                    "nombre": "Mínimo recomendado",
                    "puntos": [{"x": m["medidor"], "y": THRESHOLD} for m in low],
                },
            ],
            "fuente": "Consumo de Zeia, horario de tienda",
        }
        return [
            HallazgoData(
                detector=self.id,
                pantalla=self.pantalla,
                soles_mes=None,
                certeza=FindingCertainty.CONFIRMED,
                evidencia=evidence,
                datos={
                    "umbral": THRESHOLD,
                    "horario_tienda": list(ctx.schedule.store_ranges),
                    "medidores": low,
                    "evaluados": len(meters),
                    "monto_en": FINE_DETECTOR,
                },
            )
        ]
