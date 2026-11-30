"""Demanda cerca del límite del contrato (D§6, CA7.4)."""

from app.models.enums import FindingCertainty, Screen, Urgency
from app.services.detectors.base import ActionData, HallazgoData, SedeContext

THRESHOLD = 0.95  # hallazgo si la demanda llega al 95 % de lo contratado

PEAK = "punta"
OFF_PEAK = "fuera_punta"


class LimiteContrato:
    id = "limite_contrato"
    pantalla = Screen.FAULTS

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        rows = []
        for bill in ctx.bills:
            for kind, demand, contracted in (
                (PEAK, bill.demanda_max_punta_kw, bill.potencia_contratada_punta_kw),
                (
                    OFF_PEAK,
                    bill.demanda_max_fuera_punta_kw,
                    bill.potencia_contratada_fuera_punta_kw,
                ),
            ):
                if demand is None or not contracted:
                    continue
                rows.append(
                    {
                        "mes": bill.mes,
                        "horario": kind,
                        "demanda_kw": demand,
                        "contratada_kw": contracted,
                        "porcentaje": demand / contracted * 100,
                    }
                )
        near = [r for r in rows if r["porcentaje"] >= THRESHOLD * 100]
        if not near:
            return []
        months = sorted({r["mes"] for r in near})
        evidence = {
            "tipo": "barras",
            "titulo": "Qué tan cerca estuviste del límite de electricidad de tu contrato",
            "unidad": "% del contrato",
            "series": [
                {
                    "nombre": "Horario caro" if kind == PEAK else "Fuera del horario caro",
                    "puntos": [
                        {"x": r["mes"], "y": r["porcentaje"]} for r in rows if r["horario"] == kind
                    ],
                }
                for kind in (PEAK, OFF_PEAK)
            ]
            + [
                {
                    "nombre": "Aviso (95 %)",
                    "puntos": [{"x": b.mes, "y": THRESHOLD * 100} for b in ctx.bills],
                }
            ],
            "fuente": f"Recibos de luz, {ctx.bill_period_text()}",
        }
        return [
            HallazgoData(
                detector=self.id,
                pantalla=self.pantalla,
                soles_mes=None,
                certeza=FindingCertainty.CONFIRMED,
                evidencia=evidence,
                datos={
                    "umbral_porcentaje": THRESHOLD * 100,
                    "meses": months,
                    "cerca_del_limite": near,
                    "por_mes": rows,
                },
                accion=ActionData(
                    urgencia=Urgency.THIS_MONTH,
                    que_hacer="Evalúa con tu proveedor si conviene ampliar la potencia contratada",
                    quien="Gerencia",
                    ahorro_soles_anio=None,
                ),
            )
        ]
