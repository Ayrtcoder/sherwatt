"""Calidad de los datos: lo que encontró la limpieza (D§4, D§6, CA5.1, CA5.2).

Solo detalle técnico (pantalla "tecnico"): no tiene monto ni acción.
"""

import math
from typing import Any

from app.models.enums import FindingCertainty, Screen
from app.services.detectors.banco_condensadores import evaluate_banks
from app.services.detectors.base import HallazgoData, SedeContext, period_text

GROUP_TOLERANCE = 0.05  # los hijos suman lo mismo que el general si la diferencia es menor
NEAR_ZERO_KW = 0.1  # un medidor con |promedio| menor casi no marca

STATUS_COMPLETE = "completo"
STATUS_OVER = "suma_de_mas"
STATUS_INCOMPLETE = "incompleto"


class CalidadDatos:
    id = "calidad_datos"
    pantalla = Screen.TECHNICAL

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        summary = ctx.ingestion_summary or {}
        groups = self._groups(ctx)
        energy = ctx.monthly_energy
        unreliable = [
            {"medidor": row.meter, "mes": row.mes, "columna": column}
            for row in energy.itertuples()
            for column in ("kwh", "kvarh")
            if column in energy.columns and _is_missing(getattr(row, column))
        ]
        near_zero = sorted(
            m.name
            for m in ctx.meters
            if not m.duplicate_of and not math.isnan(m.mean_kw) and abs(m.mean_kw) < NEAR_ZERO_KW
        )
        unlinked = list(ctx.plan.medidores_sin_unir) if ctx.plan is not None else []
        _, banks_skipped = evaluate_banks(ctx)
        removed = int(summary.get("filas_repetidas_eliminadas") or 0)
        pairs = list(summary.get("pares_duplicados") or [])

        issues = (
            removed
            or pairs
            or any(g["estado"] != STATUS_COMPLETE for g in groups)
            or unreliable
            or near_zero
            or unlinked
            or banks_skipped
        )
        if not issues or not groups:
            # Sin grupos no hay con qué graficar la evidencia; el resto queda en el log.
            return []

        months = sorted({mes for g in groups for mes in g["por_mes"]})
        evidence = {
            "tipo": "barras",
            "titulo": "Cuánto suman los sensores de cada tablero frente a su sensor general",
            "unidad": "%",
            "series": [
                {
                    "nombre": g["medidor_general"],
                    "puntos": [{"x": mes, "y": g["por_mes"].get(mes)} for mes in months],
                }
                for g in groups
            ],
            "fuente": f"Consumo de Zeia, {period_text(months)}",
        }
        return [
            HallazgoData(
                detector=self.id,
                pantalla=self.pantalla,
                soles_mes=None,
                certeza=FindingCertainty.CONFIRMED,
                evidencia=evidence,
                datos={
                    "filas_leidas": summary.get("filas_leidas"),
                    "filas_repetidas_eliminadas": removed,
                    "medidores_duplicados": pairs,
                    "grupos": groups,
                    "contadores_no_confiables": unreliable,
                    "medidores_casi_en_cero": near_zero,
                    "umbral_casi_en_cero_kw": NEAR_ZERO_KW,
                    "medidores_sin_unir_al_plano": unlinked,
                    "bancos_no_evaluados": banks_skipped,
                },
            )
        ]

    @staticmethod
    def _groups(ctx: SedeContext) -> list[dict[str, Any]]:
        """Suma de los hijos ÷ general, en los intervalos con dato de todos (D§4 paso 5)."""
        result = []
        for general in ctx.generals:
            children = sorted(
                m.name for m in ctx.meters if m.parent == general and not m.duplicate_of
            )
            columns = [general, *children]
            if not children or any(c not in ctx.kw_wide.columns for c in columns):
                continue
            kw = ctx.kw_wide[columns].dropna()
            if kw.empty or kw[general].mean() == 0:
                continue
            share = float(kw[children].sum(axis=1).mean() / kw[general].mean())
            by_month = {
                str(mes): float(grp[children].sum(axis=1).mean() / grp[general].mean() * 100)
                for mes, grp in kw.groupby(kw.index.strftime("%Y-%m"))
                if grp[general].mean() != 0
            }
            if abs(share - 1) < GROUP_TOLERANCE:
                status = STATUS_COMPLETE
            elif share > 1:
                status = STATUS_OVER
            else:
                status = STATUS_INCOMPLETE
            result.append(
                {
                    "medidor_general": general,
                    "medidores_hijos": children,
                    "intervalos": len(kw),
                    "porcentaje_hijos": share * 100,
                    "por_mes": by_month,
                    "estado": status,
                }
            )
        return result


def _is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, float) and math.isnan(value))
