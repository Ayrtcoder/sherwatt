"""Electricidad que pagas y ningún sensor mide (D§6, CA5.3)."""

from app.models.enums import FindingCertainty, Screen, Urgency
from app.services.detectors.base import ActionData, HallazgoData, SedeContext
from app.services.detectors.reparto_por_area import split_month

MAX_UNMEASURED_SHARE = 0.10  # hallazgo si queda sin medir más que esta parte


class SinMedir:
    id = "sin_medir"
    pantalla = Screen.ACTIONS

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        generals = ctx.generals
        if not ctx.bills or not generals:
            return []
        months = []
        skipped = []
        for bill in ctx.bills:
            billed = (bill.energia_mwh or 0.0) * 1000
            values = [ctx.energy(g, bill.mes, "kwh") for g in generals]
            if billed <= 0 or any(v is None for v in values):
                skipped.append(bill.mes)
                continue
            measured = sum(v for v in values if v is not None)
            months.append(
                {
                    "mes": bill.mes,
                    "facturado_kwh": billed,
                    "medido_kwh": measured,
                    "porcentaje_medido": measured / billed * 100,
                    "porcentaje_sin_medir": (1 - measured / billed) * 100,
                }
            )
        if not months:
            return []
        billed_total = sum(m["facturado_kwh"] for m in months)
        measured_total = sum(m["medido_kwh"] for m in months)
        share = 1 - measured_total / billed_total
        if share <= MAX_UNMEASURED_SHARE:
            return []

        # El monto es el mismo "Sin medir" de la pantalla de plata (reparto_por_area).
        soles = [split_month(ctx, bill).sin_medir for bill in ctx.bills]
        soles_mes = sum(soles) / len(soles)
        evidence = {
            "tipo": "barras",
            "titulo": "Cuánta electricidad te facturaron y cuánta midieron tus sensores",
            "unidad": "kWh",
            "series": [
                {
                    "nombre": "Te facturaron",
                    "puntos": [{"x": m["mes"], "y": m["facturado_kwh"]} for m in months],
                },
                {
                    "nombre": "Midieron tus sensores",
                    "puntos": [{"x": m["mes"], "y": m["medido_kwh"]} for m in months],
                },
            ],
            "fuente": f"Recibos de luz y consumo de Zeia, {ctx.bill_period_text()}",
        }
        return [
            HallazgoData(
                detector=self.id,
                pantalla=self.pantalla,
                soles_mes=soles_mes,
                certeza=FindingCertainty.CONFIRMED,
                evidencia=evidence,
                datos={
                    "medidores_generales": generals,
                    "porcentaje_sin_medir": share * 100,
                    "umbral_porcentaje": MAX_UNMEASURED_SHARE * 100,
                    "por_mes": months,
                    "meses_sin_dato": skipped,
                    "soles_sin_medir_por_mes": {
                        bill.mes: value for bill, value in zip(ctx.bills, soles, strict=True)
                    },
                },
                accion=ActionData(
                    urgencia=Urgency.PLAN,
                    que_hacer="Pon sensores en los circuitos que hoy no se miden",
                    quien="Mantenimiento",
                    costo=None,
                    ahorro_soles_anio=None,
                ),
            )
        ]
