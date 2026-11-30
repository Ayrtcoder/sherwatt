"""Subida del precio de la energía (D§6, CA4.2, CA4.3)."""

from app.config import IGV
from app.models.enums import FindingCertainty, Screen, Urgency
from app.services.detectors.base import ActionData, HallazgoData, SedeContext

BASE_MONTHS = 3  # promedio de los 3 primeros meses
MIN_BILLS = BASE_MONTHS + 1  # con menos de 4 recibos no se evalúa
RISE_THRESHOLD = 0.50  # hallazgo si el precio sube más de 50 %


class PrecioEnergia:
    id = "precio_energia"
    pantalla = Screen.MONEY

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        bills = [b for b in ctx.bills if b.precio_energia_usd_mwh is not None]
        if len(bills) < MIN_BILLS:
            return []
        base = sum(b.precio_energia_usd_mwh for b in bills[:BASE_MONTHS]) / BASE_MONTHS
        months = []
        for bill in bills:
            price = bill.precio_energia_usd_mwh
            rises = price > base * (1 + RISE_THRESHOLD)
            overcost = (
                (price - base) * (bill.energia_mwh or 0.0) * ctx.exchange_rate * (1 + IGV)
                if rises
                else 0.0
            )
            months.append(
                {
                    "mes": bill.mes,
                    "precio_usd_mwh": price,
                    "energia_mwh": bill.energia_mwh,
                    "sube": rises,
                    "sobrecosto_soles": overcost,
                }
            )
        affected = [m for m in months if m["sube"]]
        if not affected:
            return []
        average = sum(m["sobrecosto_soles"] for m in affected) / len(affected)
        evidence = {
            "tipo": "barras",
            "titulo": "Cuánto te cobran por cada unidad de electricidad",
            "unidad": "USD/MWh",
            "series": [
                {
                    "nombre": "Precio del mes",
                    "puntos": [{"x": m["mes"], "y": m["precio_usd_mwh"]} for m in months],
                },
                {
                    "nombre": "Promedio de los 3 primeros meses",
                    "puntos": [{"x": m["mes"], "y": base} for m in months],
                },
            ],
            "fuente": f"Recibos de luz, {ctx.bill_period_text()}",
        }
        return [
            HallazgoData(
                detector=self.id,
                pantalla=self.pantalla,
                soles_mes=average,
                certeza=FindingCertainty.CONFIRMED,
                evidencia=evidence,
                datos={
                    "precio_base_usd_mwh": base,
                    "meses_base": [m["mes"] for m in months[:BASE_MONTHS]],
                    "meses_afectados": [m["mes"] for m in affected],
                    "sobrecosto_promedio_soles": average,
                    "por_mes": months,
                },
                accion=ActionData(
                    urgencia=Urgency.THIS_MONTH,
                    que_hacer="Revisa con tu proveedor el precio de la energía de tu contrato",
                    quien="Gerencia / compras",
                    costo="Bajo (negociación)",
                    ahorro_soles_anio=None,
                ),
            )
        ]
