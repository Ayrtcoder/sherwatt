"""Equipos que se apagan días enteros en horario de tienda (D§6, CA7.2)."""

import pandas as pd

from app.models.enums import FindingCertainty, Screen, Urgency
from app.services.detectors.base import ActionData, HallazgoData, SedeContext

TYPICAL_MIN_KW = 20.0  # solo equipos con consumo típico mayor
OFF_MAX_KW = 5.0  # un día con promedio menor cuenta como apagado
MIN_DATA_SHARE = 0.85  # el día necesita al menos 85 % de intervalos con dato
INTERVALS_PER_HOUR = 4


class EquipoApagado:
    id = "equipo_apagado"
    pantalla = Screen.FAULTS

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        store_hours = set(ctx.schedule.store_hours)
        if not store_hours:
            return []
        expected = len(store_hours) * INTERVALS_PER_HOUR
        store = ctx.kw_wide[ctx.kw_wide.index.hour.isin(store_hours)]
        findings = []
        for meter in ctx.non_duplicate_meters:
            if meter not in store.columns:
                continue
            values = store[meter]
            daily = values.groupby(values.index.date).agg(["mean", "count"])
            daily = daily[daily["count"] > 0]
            if daily.empty:
                continue
            typical = float(daily["mean"].median())
            if typical <= TYPICAL_MIN_KW:
                continue
            valid = daily[daily["count"] >= MIN_DATA_SHARE * expected]
            off = valid[valid["mean"] < OFF_MAX_KW]
            if off.empty:
                continue
            findings.append(self._finding(meter, typical, daily, off, len(valid)))
        return findings

    def _finding(
        self, meter: str, typical: float, daily: pd.DataFrame, off: pd.DataFrame, evaluated: int
    ) -> HallazgoData:
        days = [str(day) for day in off.index]
        # El sensor marca potencias negativas pequeñas con el equipo apagado. No
        # existe consumo negativo: lo que se muestra se recorta a 0. La detección
        # y el consumo típico usan los valores sin recortar.
        shown = daily["mean"].clip(lower=0)
        evidence = {
            "tipo": "serie",
            "titulo": f"Cuánta electricidad usó {meter} cada día en horario de tienda",
            "unidad": "kW",
            "series": [
                {
                    "nombre": "Promedio del día",
                    "puntos": [{"x": str(d), "y": float(v)} for d, v in shown.items()],
                },
                {
                    "nombre": "Consumo típico",
                    "puntos": [{"x": str(d), "y": typical} for d in daily.index],
                },
            ],
            "fuente": "Consumo de Zeia, horario de tienda",
        }
        return HallazgoData(
            detector=self.id,
            pantalla=self.pantalla,
            soles_mes=None,
            certeza=FindingCertainty.CONFIRMED,
            evidencia=evidence,
            datos={
                "medidor": meter,
                "consumo_tipico_kw": typical,
                "dias_apagado": days,
                "cantidad_dias": len(days),
                "promedio_dias_apagado_kw": {str(d): float(shown[d]) for d in off.index},
                "dias_evaluados": evaluated,
                "umbral_tipico_kw": TYPICAL_MIN_KW,
                "umbral_apagado_kw": OFF_MAX_KW,
            },
            accion=ActionData(
                urgencia=Urgency.THIS_MONTH,
                que_hacer=f"Pide a mantenimiento revisar por qué se apaga {meter}",
                quien="Mantenimiento",
                ahorro_soles_anio=None,
            ),
        )
