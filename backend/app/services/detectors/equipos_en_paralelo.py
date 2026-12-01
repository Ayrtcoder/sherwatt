"""Dos equipos iguales que trabajan juntos y lejos de su capacidad (D§6, CA8.3)."""

import itertools
from typing import Any

from app.models.enums import FindingCertainty, Screen, Urgency
from app.services.detectors.base import (
    ActionData,
    HallazgoData,
    SedeContext,
    measured_plan_elements,
    period_text,
)
from app.services.plan.models import PlanElement, ReadType

ON_KW = 20.0  # encendido: más de esto en el intervalo
MIN_TOGETHER_SHARE = 0.75  # hallazgo si están juntos en más de esta parte del horario
MAX_DESIGN_SHARE = 0.40  # y cada promedio es menor que esta parte de su diseño

NOTE = "A verificar con mantenimiento: puede que en las horas de más demanda se necesiten los dos."


class EquiposEnParalelo:
    id = "equipos_en_paralelo"
    pantalla = Screen.ACTIONS

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        store_hours = set(ctx.schedule.store_hours)
        if not store_hours:
            return []
        elements = measured_plan_elements(ctx, ReadType.EQUIPMENT)
        in_store = ctx.kw_wide.index.hour.isin(store_hours)
        findings = []
        for a, b in itertools.combinations(elements, 2):
            if a.padre is None or a.padre != b.padre or a.medidor == b.medidor:
                continue
            finding = self._pair(ctx, a, b, in_store)
            if finding is not None:
                findings.append(finding)
        return findings

    def _pair(
        self, ctx: SedeContext, a: PlanElement, b: PlanElement, in_store: Any
    ) -> HallazgoData | None:
        if not (a.medidor and b.medidor and a.potencia_diseno_kw and b.potencia_diseno_kw):
            return None
        kw = ctx.kw_wide.loc[in_store, [a.medidor, b.medidor]].dropna()
        if kw.empty:
            return None
        together = float(((kw[a.medidor] > ON_KW) & (kw[b.medidor] > ON_KW)).mean())
        means = [float(kw[a.medidor].mean()), float(kw[b.medidor].mean())]
        designs = [a.potencia_diseno_kw, b.potencia_diseno_kw]
        shares = [m / d for m, d in zip(means, designs, strict=True)]
        if together <= MIN_TOGETHER_SHARE or any(s >= MAX_DESIGN_SHARE for s in shares):
            return None

        by_hour = kw.groupby(kw.index.hour).mean()
        labels = [f"{h:02d}:00" for h in by_hour.index]
        months = sorted(set(kw.index.strftime("%Y-%m")))
        series = [
            {
                "nombre": e.nombre,
                "puntos": [
                    {"x": x, "y": float(v)} for x, v in zip(labels, by_hour[e.medidor], strict=True)
                ],
            }
            for e in (a, b)
        ]
        if a.potencia_diseno_kw == b.potencia_diseno_kw:
            series.append(
                {
                    "nombre": "Capacidad de cada uno según el plano",
                    "puntos": [{"x": x, "y": a.potencia_diseno_kw} for x in labels],
                }
            )
        else:
            series += [
                {
                    "nombre": f"Capacidad según el plano: {e.nombre}",
                    "puntos": [{"x": x, "y": e.potencia_diseno_kw} for x in labels],
                }
                for e in (a, b)
            ]
        sheets = ", ".join(sorted({a.lamina, b.lamina}))
        evidence = {
            "tipo": "serie",
            "titulo": "Los dos equipos trabajan juntos y lejos de su capacidad",
            "unidad": "kW",
            "series": series,
            "fuente": (
                f"Consumo de Zeia y plano eléctrico (hoja {sheets}), "
                f"{period_text(months)}, horario de tienda (promedio por hora)"
            ),
        }
        return HallazgoData(
            detector=self.id,
            pantalla=self.pantalla,
            soles_mes=None,
            certeza=FindingCertainty.PROBABLE,
            nota_certeza=NOTE,
            evidencia=evidence,
            datos={
                "equipos": [a.codigo, b.codigo],
                "nombres": [a.nombre, b.nombre],
                "medidores": [a.medidor, b.medidor],
                "tablero": a.padre,
                "horario_tienda": list(ctx.schedule.store_ranges),
                "intervalos": len(kw),
                "porcentaje_juntos": together * 100,
                "promedios_kw": means,
                "potencias_diseno_kw": designs,
                "porcentajes_diseno": [s * 100 for s in shares],
                "umbral_encendido_kw": ON_KW,
                "umbral_porcentaje_juntos": MIN_TOGETHER_SHARE * 100,
                "umbral_porcentaje_diseno": MAX_DESIGN_SHARE * 100,
            },
            accion=ActionData(
                urgencia=Urgency.THIS_MONTH,
                que_hacer=(
                    "Prueba usar solo uno de estos equipos cuando hay poca carga: "
                    f"{a.nombre} y {b.nombre}"
                ),
                quien="Mantenimiento",
                costo="Bajo (prueba)",
                ahorro_soles_anio=None,
            ),
        )
