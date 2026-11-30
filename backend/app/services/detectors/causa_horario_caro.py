"""Qué tablero causa la demanda del horario caro (D§6)."""

import pandas as pd

from app.models.enums import FindingCertainty, Screen
from app.services.billing import cost_by_type
from app.services.detectors.base import HallazgoData, SedeContext

INTERVAL = pd.Timedelta("15min")


class CausaHorarioCaro:
    id = "causa_horario_caro"
    pantalla = Screen.MONEY

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        generals = ctx.generals
        months = []
        for bill in ctx.bills:
            if bill.demanda_coincidente_ts is None or not bill.demanda_coincidente_kw:
                continue
            start = pd.Timestamp(bill.demanda_coincidente_ts) - INTERVAL
            if start not in ctx.kw_wide.index:
                continue
            row = ctx.kw_wide.loc[start]
            shares = {
                g: (0.0 if pd.isna(row.get(g)) else float(row[g])) / bill.demanda_coincidente_kw
                for g in generals
            }
            months.append(
                {
                    "mes": bill.mes,
                    "intervalo": str(start),
                    "demanda_recibo_kw": bill.demanda_coincidente_kw,
                    "kw": {g: shares[g] * bill.demanda_coincidente_kw for g in generals},
                    "partes": {g: shares[g] * 100 for g in generals},
                    "cargos_demanda_soles": cost_by_type(bill, ctx.exchange_rate).demanda,
                }
            )
        if not months:
            return []
        average_share = {g: sum(m["partes"][g] for m in months) / len(months) for g in generals}
        main = max(average_share, key=lambda g: (average_share[g], g))
        soles = sum(m["cargos_demanda_soles"] * m["partes"][main] / 100 for m in months) / len(
            months
        )
        evidence = {
            "tipo": "barras",
            "titulo": (
                "Qué parte de la electricidad que usas a la vez en el horario caro va a cada área"
            ),
            "unidad": "%",
            "series": [
                {
                    "nombre": g,
                    "puntos": [{"x": m["mes"], "y": m["partes"][g]} for m in months],
                }
                for g in sorted(generals, key=lambda g: -average_share[g])
                if average_share[g] > 0
            ],
            "fuente": f"Consumo de Zeia y recibos, {ctx.bill_period_text()}",
        }
        return [
            HallazgoData(
                detector=self.id,
                pantalla=self.pantalla,
                soles_mes=soles,
                certeza=FindingCertainty.CONFIRMED,
                evidencia=evidence,
                datos={
                    "general_principal": main,
                    "parte_promedio": average_share[main],
                    "partes_promedio": average_share,
                    "por_mes": months,
                },
            )
        ]
