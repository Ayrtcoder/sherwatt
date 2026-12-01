"""Cargo por usar la red cobrado sobre más de lo medido (D§6, CA7.5)."""

from app.config import IGV
from app.models.enums import FindingCertainty, Screen, Urgency
from app.services.billing import BillData, ChargeData
from app.services.billing.calculations import concept_words
from app.services.detectors.base import ActionData, HallazgoData, SedeContext, months_text

THRESHOLD = 1.05  # hallazgo si se cobra sobre más del 105 % de la demanda máxima


def is_peak_vad_charge(concepto: str) -> bool:
    """VAD de horario caro: "vad" y ("hp" o "punta"), sin "fuera" ni "hfp"."""
    words = concept_words(concepto)
    return "vad" in words and bool(words & {"hp", "punta"}) and not words & {"fuera", "hfp"}


def _peak_vad(bill: BillData) -> ChargeData | None:
    found = [c for c in bill.cargos if is_peak_vad_charge(c.concepto)]
    return found[0] if len(found) == 1 else None


def _price_per_kw(charge: ChargeData) -> float | None:
    if charge.precio_unitario is not None:
        return charge.precio_unitario
    if charge.cantidad:
        return charge.monto / charge.cantidad
    return None


class CobroVad:
    id = "cobro_vad"
    pantalla = Screen.FAULTS

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        rows = []
        for bill in ctx.bills:
            charge = _peak_vad(bill)
            demand = bill.demanda_max_punta_kw
            if charge is None or not charge.cantidad or not demand:
                continue
            price = _price_per_kw(charge)
            if price is None:
                continue
            ratio = charge.cantidad / demand
            over = ratio > THRESHOLD
            rows.append(
                {
                    "mes": bill.mes,
                    "kw_cobrados": charge.cantidad,
                    "demanda_max_punta_kw": demand,
                    "diferencia_porcentaje": (ratio - 1) * 100,
                    "precio_kw": price,
                    "cobrado_de_mas_soles": (
                        (charge.cantidad - demand) * price * (1 + IGV) if over else 0.0
                    ),
                    "sobre_umbral": over,
                }
            )
        affected = [r for r in rows if r["sobre_umbral"]]
        if not affected:
            return []
        months = [r["mes"] for r in affected]
        total = sum(r["cobrado_de_mas_soles"] for r in affected)
        evidence = {
            "tipo": "barras",
            "titulo": "Sobre cuánta electricidad te cobraron el uso de la red en el horario caro",
            "unidad": "kW",
            "series": [
                {
                    "nombre": "Cobrado en el recibo",
                    "puntos": [{"x": r["mes"], "y": r["kw_cobrados"]} for r in rows],
                },
                {
                    "nombre": "Lo máximo que usaste",
                    "puntos": [{"x": r["mes"], "y": r["demanda_max_punta_kw"]} for r in rows],
                },
            ],
            "fuente": f"Recibos de luz, {ctx.bill_period_text()}",
        }
        return [
            HallazgoData(
                detector=self.id,
                pantalla=self.pantalla,
                soles_mes=total / len(affected),
                certeza=FindingCertainty.PROBABLE,
                nota_certeza="A verificar con el proveedor.",
                evidencia=evidence,
                datos={
                    "umbral_porcentaje": THRESHOLD * 100,
                    "meses_afectados": months,
                    "total_cobrado_de_mas_soles": total,
                    "por_mes": rows,
                },
                accion=ActionData(
                    urgencia=Urgency.THIS_MONTH,
                    que_hacer=f"Pide a tu proveedor que revise el cobro de {months_text(months)}",
                    quien="Gerencia",
                    costo="Sin costo (reclamo)",
                    ahorro_soles_anio=None,
                ),
            )
        ]
