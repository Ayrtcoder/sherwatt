"""Lo que dice el plano frente a lo máximo que se usó (D§6)."""

from decimal import ROUND_HALF_UP, Decimal

from app.models.enums import EquipmentCertainty, FindingCertainty, Screen, Urgency
from app.services.detectors.base import (
    ActionData,
    HallazgoData,
    SedeContext,
    measured_plan_elements,
    period_text,
)

MAX_DESIGN_RATIO = 2.0  # hallazgo si el diseño es más que esto × el máximo medido

NOTE_TO_CONFIRM = "El plano trae cifras por confirmar en: {names}."


def round_measured(value: float) -> float:
    """Valor medido a 1 decimal, ,05 sube (D§8)."""
    return float(Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _list_text(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1]


class PlanoVsReal:
    id = "plano_vs_real"
    pantalla = Screen.ACTIONS

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        compared = []
        for element in measured_plan_elements(ctx):
            series = ctx.kw_wide[element.medidor].dropna()
            if series.empty or element.potencia_diseno_kw is None:
                continue
            peak = float(series.max())
            compared.append(
                {
                    "element": element,
                    "codigo": element.codigo,
                    "nombre": element.nombre,
                    "medidor": element.medidor,
                    "potencia_diseno_kw": element.potencia_diseno_kw,
                    "maximo_kw": peak,
                    "momento_maximo": str(series.idxmax()),
                    "veces": element.potencia_diseno_kw / peak if peak > 0 else None,
                    "certeza_plano": element.certeza.value,
                }
            )
        oversized = [
            c for c in compared if c["potencia_diseno_kw"] > MAX_DESIGN_RATIO * c["maximo_kw"]
        ]
        if not oversized:
            return []

        to_confirm = [
            c["nombre"] for c in oversized if c["element"].certeza == EquipmentCertainty.TO_CONFIRM
        ]
        sheets = ", ".join(sorted({c["element"].lamina for c in oversized}))
        months = sorted(set(ctx.kw_wide.index.strftime("%Y-%m")))
        evidence = {
            "tipo": "plano",
            "titulo": "Lo que dice el plano frente a lo máximo que se usó",
            "elementos": [
                {
                    "elemento": c["nombre"],
                    "valor_diseno": c["potencia_diseno_kw"],
                    "valor_medido": round_measured(c["maximo_kw"]),
                    "unidad": "kW",
                }
                for c in oversized
            ],
            "fuente": (f"Plano eléctrico (hoja {sheets}) y consumo de Zeia, {period_text(months)}"),
        }
        public = [{k: v for k, v in c.items() if k != "element"} for c in compared]
        return [
            HallazgoData(
                detector=self.id,
                pantalla=self.pantalla,
                soles_mes=None,
                certeza=FindingCertainty.PROBABLE if to_confirm else FindingCertainty.CONFIRMED,
                nota_certeza=(
                    NOTE_TO_CONFIRM.format(names=_list_text(to_confirm)) if to_confirm else None
                ),
                evidencia=evidence,
                datos={
                    "sobredimensionados": [c["codigo"] for c in oversized],
                    "comparados": public,
                    "umbral_veces": MAX_DESIGN_RATIO,
                },
                accion=ActionData(
                    urgencia=Urgency.PLAN,
                    que_hacer=(
                        "Usa lo que de verdad consumes, no el plano, al cambiar equipos "
                        "o contratar potencia"
                    ),
                    quien="Gerencia / mantenimiento",
                    costo="Sin costo (planificación)",
                    ahorro_soles_anio=None,
                ),
            )
        ]
