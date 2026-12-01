"""Interfaz común de los detectores (D§6)."""

from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Protocol

import pandas as pd
from pydantic import BaseModel, field_validator

from app.models.enums import FindingCertainty, Screen, Urgency
from app.services.billing.models import BillData
from app.services.ingestion.ingest import MeterInfo, site_total
from app.services.ingestion.processed import ProcessedConsumption
from app.services.ingestion.schedule import SiteSchedule, compute_schedule
from app.services.plan.models import PlanData, PlanElement, ReadType

MONTH_NAMES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


def month_name(mes: str) -> str:
    """'2026-04' → 'abril'."""
    return MONTH_NAMES[int(mes[5:7]) - 1]


def months_text(months: list[str]) -> str:
    """['2026-04', '2026-05', '2026-06'] → 'abril, mayo y junio'."""
    names = [month_name(mes) for mes in sorted(months)]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " y " + names[-1]


def period_text(months: list[str]) -> str:
    """'abril a septiembre de 2026' (o con los dos años si cambian)."""
    first, last = min(months), max(months)
    if first[:4] == last[:4]:
        return f"{month_name(first)} a {month_name(last)} de {last[:4]}"
    return f"{month_name(first)} de {first[:4]} a {month_name(last)} de {last[:4]}"


def require_evidence(evidencia: dict[str, Any] | None) -> dict[str, Any]:
    """Regla 4 de AGENTS.md: ningún hallazgo sin evidencia (ni vacía)."""
    if not evidencia:
        raise ValueError("Un hallazgo necesita evidencia: no puede faltar ni estar vacía.")
    return evidencia


class ActionData(BaseModel):
    """Acción que propone un detector. La urgencia la decide Python (CA8.1)."""

    urgencia: Urgency
    que_hacer: str | None = None
    quien: str | None = None
    costo: str | None = None
    ahorro_soles_anio: float | None = None  # None = ahorro desconocido, no suma


class HallazgoData(BaseModel):
    """Lo que devuelve un detector: cifras y evidencia, sin textos finales."""

    detector: str
    pantalla: Screen
    soles_mes: float | None
    certeza: FindingCertainty
    nota_certeza: str | None = None
    evidencia: dict[str, Any]
    datos: dict[str, Any]
    accion: ActionData | None = None

    @field_validator("evidencia")
    @classmethod
    def _evidence_not_empty(cls, value: dict[str, Any]) -> dict[str, Any]:
        return require_evidence(value)


@dataclass
class SedeContext:
    """Datos de una sede que usan los detectores."""

    meters: list[MeterInfo]
    consumption: pd.DataFrame  # meter, ts, kw, kvar, muestras
    monthly_energy: pd.DataFrame  # meter, mes, kwh, kvarh
    bills: list[BillData]
    exchange_rate: float
    plan: PlanData | None = None  # plano.json; None si la sede no tiene plano
    ingestion_summary: dict[str, Any] | None = None  # ingesta.json; None si no hay
    schedule: SiteSchedule = field(init=False)

    def __post_init__(self) -> None:
        self.bills = sorted(self.bills, key=lambda bill: bill.mes)
        self.schedule = compute_schedule(self.site_total_kw)

    @classmethod
    def from_processed(
        cls,
        processed: ProcessedConsumption,
        bills: list[BillData],
        exchange_rate: float,
        plan: PlanData | None = None,
    ) -> "SedeContext":
        return cls(
            meters=processed.meters,
            consumption=processed.consumption,
            monthly_energy=processed.monthly_energy,
            bills=bills,
            exchange_rate=exchange_rate,
            plan=plan,
            ingestion_summary=processed.summary,
        )

    @property
    def generals(self) -> list[str]:
        """Medidores generales no duplicados (los que suman el total de la sede)."""
        return sorted(m.name for m in self.meters if m.is_general and not m.duplicate_of)

    @property
    def non_duplicate_meters(self) -> list[str]:
        return sorted(m.name for m in self.meters if not m.duplicate_of)

    @cached_property
    def kw_wide(self) -> pd.DataFrame:
        """Potencia activa cada 15 minutos, una columna por medidor."""
        return self.consumption.pivot(index="ts", columns="meter", values="kw")

    @cached_property
    def kvar_wide(self) -> pd.DataFrame:
        """Potencia reactiva cada 15 minutos, una columna por medidor."""
        return self.consumption.pivot(index="ts", columns="meter", values="kvar")

    @cached_property
    def site_total_kw(self) -> pd.Series:
        return site_total(self.consumption, self.generals)

    def energy(self, meter: str, mes: str, column: str) -> float | None:
        """kwh o kvarh de un medidor en un mes (None si falta o no es confiable)."""
        rows = self.monthly_energy[
            (self.monthly_energy["meter"] == meter) & (self.monthly_energy["mes"] == mes)
        ]
        if rows.empty or pd.isna(rows.iloc[0][column]):
            return None
        return float(rows.iloc[0][column])

    def bill_period_text(self) -> str:
        return period_text([bill.mes for bill in self.bills])


def measured_plan_elements(ctx: SedeContext, kind: ReadType | None = None) -> list[PlanElement]:
    """Elementos del plano (del tipo pedido) unidos a un medidor no duplicado con datos y
    con potencia de diseño. Vacía si la sede no tiene plano."""
    if ctx.plan is None:
        return []
    usable = set(ctx.non_duplicate_meters) & set(ctx.kw_wide.columns)
    return [
        e
        for e in ctx.plan.elementos
        if (kind is None or e.tipo == kind)
        and e.medidor in usable
        and e.potencia_diseno_kw is not None
        and e.potencia_diseno_kw > 0
    ]


class Detector(Protocol):
    """Un detector: recibe la sede y devuelve sus hallazgos."""

    id: str
    pantalla: Screen

    def run(self, ctx: SedeContext) -> list[HallazgoData]: ...
