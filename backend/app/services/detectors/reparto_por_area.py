"""Reparto del gasto por área (D§5 "Reparto por área", D§6, CA6.1)."""

from dataclasses import dataclass

import pandas as pd

from app.config import HORA_PUNTA_FIN, HORA_PUNTA_INICIO
from app.models.enums import FindingCertainty, Screen
from app.services.billing import BillData, cost_by_type, total_in_soles
from app.services.detectors.base import HallazgoData, SedeContext

UNMEASURED = "Sin medir"
MIN_SOLES_MONTH = 1.0  # no se listan generales con menos de S/ 1 al mes
INTERVAL = pd.Timedelta("15min")


@dataclass(frozen=True)
class MonthSplit:
    mes: str
    areas: dict[str, float]  # soles con IGV por medidor general
    sin_medir: float
    total: float
    demand_ts: pd.Timestamp | None  # inicio del intervalo usado para la demanda
    fines_to: str | None  # general al que va la multa


def _demand_interval(ctx: SedeContext, bill: BillData) -> tuple[pd.Timestamp | None, float | None]:
    """Intervalo de 15 minutos y demanda de referencia del recibo.

    Con demanda coincidente: el intervalo que empieza 15 minutos antes de la
    hora del recibo. Si no la trae: el pico del total de la sede en horario
    caro de ese mes, contra la demanda máxima de punta del recibo.
    """
    if bill.demanda_coincidente_ts is not None and bill.demanda_coincidente_kw:
        return pd.Timestamp(bill.demanda_coincidente_ts) - INTERVAL, bill.demanda_coincidente_kw
    total = ctx.site_total_kw
    in_month = total[(total.index.strftime("%Y-%m") == bill.mes)]
    peak_hours = in_month[
        (in_month.index.hour >= HORA_PUNTA_INICIO) & (in_month.index.hour < HORA_PUNTA_FIN)
    ]
    if peak_hours.empty or not bill.demanda_max_punta_kw:
        return None, None
    return peak_hours.idxmax(), bill.demanda_max_punta_kw


def split_month(ctx: SedeContext, bill: BillData) -> MonthSplit:
    """Reparte el recibo de un mes entre los medidores generales y "sin medir"."""
    generals = ctx.generals
    cost = cost_by_type(bill, ctx.exchange_rate)
    total = total_in_soles(bill, ctx.exchange_rate)
    areas = {general: 0.0 for general in generals}

    # Energía, otros cargos y cargos fijos: según la parte de la energía facturada.
    billed_kwh = (bill.energia_mwh or 0.0) * 1000
    if billed_kwh > 0:
        energy_and_other = cost.electricidad + cost.otros
        for general in generals:
            kwh = ctx.energy(general, bill.mes, "kwh") or 0.0
            areas[general] += energy_and_other * kwh / billed_kwh

    # Demanda: según la parte de cada general en el intervalo de la demanda del recibo.
    start, reference_kw = _demand_interval(ctx, bill)
    if start is not None and reference_kw:
        row = ctx.kw_wide.loc[start] if start in ctx.kw_wide.index else None
        for general in generals:
            kw = 0.0 if row is None or pd.isna(row.get(general)) else float(row[general])
            areas[general] += cost.demanda * kw / reference_kw

    # Multa por reactiva: al general con más reactiva del mes.
    kvarh = {g: ctx.energy(g, bill.mes, "kvarh") for g in generals}
    with_data = {g: v for g, v in kvarh.items() if v is not None}
    fines_to = max(with_data, key=lambda g: (with_data[g], g)) if with_data else None
    if fines_to is not None:
        areas[fines_to] += cost.multas

    return MonthSplit(
        mes=bill.mes,
        areas=areas,
        sin_medir=total - sum(areas.values()),
        total=total,
        demand_ts=start,
        fines_to=fines_to,
    )


class RepartoPorArea:
    id = "reparto_por_area"
    pantalla = Screen.MONEY

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        if not ctx.bills or not ctx.generals:
            return []
        months = [split_month(ctx, bill) for bill in ctx.bills]
        count = len(months)
        grand_total = sum(m.total for m in months)
        if grand_total <= 0:
            return []

        sums = {general: sum(m.areas[general] for m in months) for general in ctx.generals}
        sums[UNMEASURED] = sum(m.sin_medir for m in months)
        listed = {
            area: value
            for area, value in sums.items()
            if area == UNMEASURED or value / count >= MIN_SOLES_MONTH
        }
        by_area = sorted(
            (
                {
                    "area": area,
                    "soles_mes": value / count,
                    "porcentaje": value / grand_total * 100,
                }
                for area, value in listed.items()
            ),
            key=lambda item: -item["soles_mes"],
        )
        by_month = [
            {
                "mes": m.mes,
                # Todos los generales (también los omitidos), para que el mes cuadre.
                "areas": dict(m.areas),
                "sin_medir": m.sin_medir,
                "total": m.total,
                "intervalo_demanda": None if m.demand_ts is None else str(m.demand_ts),
                "multa_a": m.fines_to,
            }
            for m in months
        ]
        evidence = {
            "tipo": "barras",
            "titulo": "Cuánto paga cada área al mes (estimado)",
            "unidad": "S/",
            "series": [
                {
                    "nombre": item["area"],
                    "puntos": [
                        {
                            "x": month["mes"],
                            "y": month["sin_medir"]
                            if item["area"] == UNMEASURED
                            else month["areas"][item["area"]],
                        }
                        for month in by_month
                    ],
                }
                for item in by_area
            ],
            "fuente": f"Consumo de Zeia y recibos, {ctx.bill_period_text()}",
        }
        return [
            HallazgoData(
                detector=self.id,
                pantalla=self.pantalla,
                soles_mes=grand_total / count,
                certeza=FindingCertainty.PROBABLE,
                nota_certeza="Reparto estimado con los sensores; lo no medido va a 'Sin medir'.",
                evidencia=evidence,
                datos={
                    "gasto_mensual_promedio": grand_total / count,
                    "meses": count,
                    "por_area": by_area,
                    "por_mes": by_month,
                    "omitidos": sorted(set(sums) - set(listed)),
                },
            )
        ]
