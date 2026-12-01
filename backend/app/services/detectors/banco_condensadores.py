"""Equipo que evita la multa por reactiva (banco de condensadores) que no rinde (D§6, CA7.1)."""

import logging
import math
from dataclasses import dataclass
from typing import Any

import pandas as pd

from app.models.enums import ChargeCategory, FindingCertainty, Screen, Urgency
from app.services.billing import charge_in_soles
from app.services.detectors.base import ActionData, HallazgoData, SedeContext, period_text
from app.services.ingestion.ingest import MeterInfo
from app.services.plan.models import Magnitude, PlanElement, ReadType
from app.services.plan.rules import BankCapacity, bank_capacity

logger = logging.getLogger(__name__)

MAX_POWER_FACTOR = 0.96  # se evalúa si el factor de potencia del general es menor
MIN_CAPACITY_SHARE = 0.60  # hallazgo si compensa menos que esta parte de su capacidad
MONTHS_PER_YEAR = 12

NOTE_MEASURED = "Rendimiento medido; la causa la confirma mantenimiento."
NOTE_FIGURES = (
    "El plano da cifras distintas para el tamaño del equipo ({values}); usamos la menor, {chosen}."
)
REASON_NO_CAPACITY = "el plano no trae su capacidad"
REASON_NO_METER = "su tablero no tiene un sensor general"
REASON_INCOMPLETE = "los sensores de su tablero no suman lo mismo que el general"
REASON_NO_DATA = "no hay datos en horario de tienda"


def _number(value: float) -> str:
    """Cifra con coma decimal: 12.5 → '12,5'."""
    return f"{value:g}".replace(".", ",")


def _list_text(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " y " + items[-1]


@dataclass
class _Bank:
    """Un banco que se evaluó, con sus cifras."""

    element: PlanElement
    capacity: BankCapacity
    general: str
    children: list[str]
    power_factor: float
    intervals: int
    demand: pd.Series  # Σ kVAr de los hijos, cada 15 minutos
    compensation: pd.Series  # Σ kVAr de los hijos − kVAr del general

    @property
    def median(self) -> float:
        return float(self.compensation.median())

    @property
    def share(self) -> float:
        return self.median / self.capacity.kvar


def _measure(
    ctx: SedeContext,
    element: PlanElement,
    capacity: BankCapacity,
    general: MeterInfo,
    in_store: Any,
) -> _Bank | None:
    children = sorted(m.name for m in ctx.meters if m.parent == general.name and not m.duplicate_of)
    columns = [general.name, *children]
    if not children or any(c not in ctx.kvar_wide.columns for c in columns):
        return None
    kvar = ctx.kvar_wide.loc[in_store, columns].dropna()
    if kvar.empty:
        return None
    p = float(ctx.kw_wide.loc[in_store, general.name].mean())
    q = float(ctx.kvar_wide.loc[in_store, general.name].mean())
    if math.isnan(p) or math.isnan(q) or math.hypot(p, q) == 0:
        return None
    demand = kvar[children].sum(axis=1)
    return _Bank(
        element=element,
        capacity=capacity,
        general=general.name,
        children=children,
        power_factor=p / math.hypot(p, q),
        intervals=len(kvar),
        demand=demand,
        compensation=demand - kvar[general.name],
    )


def evaluate_banks(ctx: SedeContext) -> tuple[list[_Bank], list[dict[str, str]]]:
    """Bancos del plano que se pueden evaluar (con sus cifras) y los que no (con el motivo).

    Sin plano o sin horario de tienda, ninguno. La usan banco_condensadores y calidad_datos.
    """
    if ctx.plan is None:
        return [], []
    store_hours = set(ctx.schedule.store_hours)
    if not store_hours:
        return [], []
    in_store = ctx.kvar_wide.index.hour.isin(store_hours)
    meters = {m.name: m for m in ctx.meters}
    by_code = {e.codigo: e for e in ctx.plan.elementos}

    evaluated: list[_Bank] = []
    skipped: list[dict[str, str]] = []
    for position, element in enumerate(ctx.plan.elementos):
        if element.tipo != ReadType.CAPACITOR_BANK:
            continue
        capacity = bank_capacity(ctx.plan.lectura.elementos[position])
        parent = by_code.get(element.padre) if element.padre else None
        general = meters.get(parent.medidor) if parent and parent.medidor else None
        reason = None
        if capacity is None:
            reason = REASON_NO_CAPACITY
        elif general is None or not general.is_general or general.duplicate_of:
            reason = REASON_NO_METER
        elif not general.group_complete:
            reason = REASON_INCOMPLETE
        bank = None
        if reason is None and capacity is not None and general is not None:
            bank = _measure(ctx, element, capacity, general, in_store)
            if bank is None:
                reason = REASON_NO_DATA
        if reason is not None:
            skipped.append({"banco": element.codigo, "motivo": reason})
            logger.info("Banco %s no evaluado: %s", element.codigo, reason)
        elif bank is not None:
            evaluated.append(bank)
    return evaluated, skipped


class BancoCondensadores:
    id = "banco_condensadores"
    pantalla = Screen.FAULTS

    def run(self, ctx: SedeContext) -> list[HallazgoData]:
        evaluated, skipped = evaluate_banks(ctx)
        failing = [
            b
            for b in evaluated
            if b.power_factor < MAX_POWER_FACTOR and b.share < MIN_CAPACITY_SHARE
        ]
        fines = {
            bill.mes: sum(
                charge_in_soles(c, ctx.exchange_rate)
                for c in bill.cargos
                if c.categoria == ChargeCategory.REACTIVE
            )
            for bill in ctx.bills
        }
        if not failing or not any(v > 0 for v in fines.values()):
            return []
        fine = sum(fines.values()) / len(fines)
        # La multa es una sola: va al banco cuyo general tiene más reactiva en el período.
        payer = max(failing, key=lambda b: self._kvarh(ctx, b.general))
        return [
            self._finding(ctx, bank, fine if bank is payer else None, fines, skipped)
            for bank in failing
        ]

    @staticmethod
    def _kvarh(ctx: SedeContext, meter: str) -> float:
        rows = ctx.monthly_energy[ctx.monthly_energy["meter"] == meter]["kvarh"]
        return float(rows.sum(skipna=True))

    def _finding(
        self,
        ctx: SedeContext,
        bank: _Bank,
        soles: float | None,
        fines: dict[str, float],
        skipped: list[dict[str, str]],
    ) -> HallazgoData:
        capacity = bank.capacity
        # Cifras distintas del plano: las de título y la suma de los escalones.
        titles = {round(f.valor, 2) for f in capacity.figures if f.magnitud == Magnitude.KVAR}
        steps = {capacity.steps_kvar} if capacity.steps_kvar is not None else set()
        values = sorted(titles | steps, reverse=True)
        note = NOTE_MEASURED
        if capacity.conflicting:
            note += " " + NOTE_FIGURES.format(
                values=_list_text([_number(v) for v in values]), chosen=_number(capacity.kvar)
            )

        hours = bank.compensation.index.hour
        demand_by_hour = bank.demand.groupby(hours).median()
        comp_by_hour = bank.compensation.groupby(hours).median()
        labels = [f"{h:02d}:00" for h in demand_by_hour.index]
        months = sorted(set(bank.compensation.index.strftime("%Y-%m")))
        evidence = {
            "tipo": "serie",
            "titulo": "Lo que piden los equipos vs. lo que compensa el equipo antimulta",
            "unidad": "kVAr",
            "series": [
                {
                    "nombre": "Piden los equipos",
                    "puntos": [
                        {"x": x, "y": float(v)} for x, v in zip(labels, demand_by_hour, strict=True)
                    ],
                },
                {
                    "nombre": "Compensa hoy",
                    "puntos": [
                        {"x": x, "y": float(v)} for x, v in zip(labels, comp_by_hour, strict=True)
                    ],
                },
                {
                    "nombre": "Tamaño según el plano",
                    "puntos": [{"x": x, "y": capacity.kvar} for x in labels],
                },
            ],
            "fuente": (
                f"Consumo de Zeia y plano eléctrico (hoja {bank.element.lamina}), "
                f"{period_text(months)}, horario de tienda"
            ),
        }
        return HallazgoData(
            detector=self.id,
            pantalla=self.pantalla,
            soles_mes=soles,
            certeza=FindingCertainty.CONFIRMED,
            nota_certeza=note,
            evidencia=evidence,
            datos={
                "banco": bank.element.codigo,
                "nombre_banco": bank.element.nombre,
                "tablero": bank.element.padre,
                "medidor_general": bank.general,
                "medidores_hijos": bank.children,
                "horario_tienda": list(ctx.schedule.store_ranges),
                "factor_potencia": bank.power_factor,
                "umbral_factor_potencia": MAX_POWER_FACTOR,
                "capacidad_kvar": capacity.kvar,
                "cifras_plano_kvar": values,
                "escalones_kvar": capacity.steps_kvar,
                "cifras_distintas": capacity.conflicting,
                "intervalos": bank.intervals,
                "compensacion_mediana_kvar": bank.median,
                "demanda_mediana_kvar": float(bank.demand.median()),
                "porcentaje_capacidad": bank.share * 100,
                "umbral_porcentaje_capacidad": MIN_CAPACITY_SHARE * 100,
                "multa_por_mes": fines if soles is not None else {},
                "no_evaluados": skipped,
            },
            accion=ActionData(
                urgencia=Urgency.NOW,
                que_hacer=f"Pide a mantenimiento revisar este equipo: {bank.element.nombre}",
                quien="Mantenimiento",
                costo="Bajo (revisión)",
                ahorro_soles_anio=None if soles is None else soles * MONTHS_PER_YEAR,
            ),
        )
