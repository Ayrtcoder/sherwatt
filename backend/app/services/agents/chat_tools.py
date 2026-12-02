"""Herramientas del chat (D§7, B16): funciones de Python que dan las cifras.

El agente del chat nunca calcula: pide estas herramientas y copia sus cifras
(NF1). Cada resultado es JSON con montos ya redondeados como en las pantallas,
la unidad de lo técnico en el nombre del campo y su `fuente`. Un dato que no
existe se devuelve como error en lenguaje simple, con lo que sí hay.
"""

import json
import logging
import re
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func
from sqlmodel import Session, select

from app.config import Settings
from app.models import (
    Action,
    Consumption15Min,
    Equipment,
    Finding,
    Meter,
    MonthlyEnergy,
    Screen,
    Site,
)
from app.services import site_views
from app.services.agents.advisor_context import VisibleNames, catalog, summary
from app.services.agents.llm import ToolCall, ToolResult, ToolSpec
from app.services.areas import AreaName, load_areas
from app.services.billing import BillData, charge_in_soles, cost_by_type, round_soles
from app.services.billing.stored import load_site_bills
from app.services.detectors.base import (
    ActionData,
    HallazgoData,
    month_name,
    months_text,
    period_text,
)
from app.services.site_folder import site_folder

logger = logging.getLogger(__name__)

MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
PRICE_DECIMALS = 2
KW_DECIMALS = 1
RATIO_DECIMALS = 1
MAX_LISTED_NAMES = 40
FINDINGS_SOURCE = "Hallazgos de Sherwatt para esta sede"
MSG_BAD_ARGUMENTS = "Los datos de la consulta no son válidos."
MSG_UNKNOWN_TOOL = "Esa consulta no existe."
MSG_TOOL_FAILED = "No se pudo obtener ese dato."


class ToolFailureError(Exception):
    """El dato pedido no existe; el mensaje es simple y dice lo que sí hay."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass
class ChatContext:
    session: Session
    site: Site
    settings: Settings

    @property
    def site_id(self) -> int:
        return self.site.id or 0


@dataclass
class ToolRun:
    """Una herramienta ejecutada: lo que vuelve a la IA y lo que se usa en NF1."""

    result: ToolResult
    output: dict[str, Any]

    @property
    def source(self) -> str | None:
        return None if self.result.is_error else self.output.get("fuente")


# --- Ayudas ---------------------------------------------------------------------------


def _bills(ctx: ChatContext) -> list[BillData]:
    return load_site_bills(ctx.session, ctx.site_id)


def _bills_source(bills: list[BillData]) -> str:
    return f"Recibos de luz, {_period([b.mes for b in bills])}"


def _month_label(mes: str) -> str:
    return f"{month_name(mes)} de {mes[:4]}"


def _period(months: list[str]) -> str:
    return _month_label(months[0]) if len(set(months)) == 1 else period_text(months)


def _normalize(text: str) -> str:
    plain = unicodedata.normalize("NFD", text.casefold())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return " ".join(plain.split())


def _check_month(value: str | None, field: str) -> None:
    if value is not None and not MONTH.match(value):
        raise ToolFailureError(f"{field} debe tener el formato AAAA-MM (año y mes).")


def _areas(ctx: ChatContext) -> dict[str, AreaName]:
    if not ctx.site.carpeta:
        return {}
    return load_areas(site_folder(ctx.settings.data_dir, ctx.site.carpeta))


def _visible_names(ctx: ChatContext) -> VisibleNames:
    """Los mismos nombres visibles que usó el asesor (B14), desde la base."""
    meters = {m.id: m.nombre for m in _meters(ctx)}
    equipment: dict[str, str] = {}
    for row in _equipment(ctx):
        if row.codigo:
            equipment[row.codigo] = row.nombre
        if row.medidor_id in meters:
            equipment[meters[row.medidor_id]] = row.nombre
    areas = {meter: row.area for meter, row in _areas(ctx).items()}
    return VisibleNames(equipment, areas)


def _meters(ctx: ChatContext) -> list[Meter]:
    return list(ctx.session.exec(select(Meter).where(Meter.sede_id == ctx.site_id)).all())


def _equipment(ctx: ChatContext) -> list[Equipment]:
    return list(
        ctx.session.exec(
            select(Equipment).where(Equipment.sede_id == ctx.site_id).order_by(Equipment.id)
        ).all()
    )


def _findings(ctx: ChatContext) -> list[Finding]:
    return list(
        ctx.session.exec(
            select(Finding).where(Finding.sede_id == ctx.site_id).order_by(Finding.id)
        ).all()
    )


def _actions(ctx: ChatContext) -> dict[int, Action]:
    rows = ctx.session.exec(select(Action).where(Action.sede_id == ctx.site_id)).all()
    return {row.hallazgo_id: row for row in rows}


def _soles(value: float | None) -> int | None:
    return None if value is None else round_soles(value)


def _action_view(action: Action | None) -> dict[str, Any] | None:
    if action is None:
        return None
    return {
        "urgencia": action.urgencia.value,
        "que_hacer": action.que_hacer,
        "quien": action.quien,
        "costo": action.costo,
        "ahorro_soles_anio": _soles(action.ahorro_soles_anio),
    }


# --- Herramientas ---------------------------------------------------------------------


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EquipmentArgs(NoArgs):
    equipo: str = Field(min_length=1)
    desde: str | None = None
    hasta: str | None = None


class FindingArgs(NoArgs):
    id: int


class BillArgs(NoArgs):
    mes: str


def site_summary(ctx: ChatContext, _args: NoArgs) -> dict[str, Any]:
    """resumen_sede: lo mismo que ve el gerente en «Mis sedes» y en /plata."""
    bills = _bills(ctx)
    if not bills:
        raise ToolFailureError("Esta sede todavía no tiene recibos de luz cargados.")
    money = site_views.money(ctx.session, ctx.site_id, ctx.settings)
    actions = _actions(ctx).values()
    recoverable = sum(round_soles(a.ahorro_soles_anio or 0.0) for a in actions)
    faults = site_views.faults(ctx.session, ctx.site_id)
    return {
        "fuente": _bills_source(bills),
        "sede": ctx.site.nombre,
        "periodo": _period([b.mes for b in bills]),
        "meses_con_recibo": [b.mes for b in bills],
        "gasto_total_periodo_soles": money.total_periodo,
        "gasto_mensual_promedio_soles": money.promedio_mensual,
        "recuperable_al_anio_soles": recoverable,
        "fallas_encontradas": len(faults),
        "tipo_cambio_soles_por_dolar": ctx.settings.tipo_cambio,
    }


def spend_by_area(ctx: ChatContext, _args: NoArgs) -> dict[str, Any]:
    """gasto_por_area: el reparto de /plata."""
    money = site_views.money(ctx.session, ctx.site_id, ctx.settings)
    if not money.por_area:
        raise ToolFailureError("Esta sede no tiene el gasto repartido por áreas.")
    split = next((f for f in _findings(ctx) if f.detector == site_views.AREA_SPLIT_DETECTOR), None)
    source = (split.evidencia.get("fuente") if split else None) or _bills_source(_bills(ctx))
    return {
        "fuente": source,
        "es_estimado": money.es_estimado,
        "areas": [
            {"area": a.area, "soles_mes": a.soles_mes, "porcentaje": a.porcentaje}
            for a in money.por_area
        ],
    }


def spend_by_month(ctx: ChatContext, _args: NoArgs) -> dict[str, Any]:
    """gasto_por_mes: el gasto de cada recibo por tipo, la energía y su precio."""
    bills = _bills(ctx)
    if not bills:
        raise ToolFailureError("Esta sede todavía no tiene recibos de luz cargados.")
    rate = ctx.settings.tipo_cambio
    months = []
    for bill in bills:
        costs = asdict(cost_by_type(bill, rate).rounded())
        months.append(
            {
                "mes": bill.mes,
                "nombre_mes": _month_label(bill.mes),
                **{f"{key}_soles": value for key, value in costs.items()},
                "energia_kwh": None
                if bill.energia_mwh is None
                else round_soles(bill.energia_mwh * 1000),
                "precio_usd_mwh": None
                if bill.precio_energia_usd_mwh is None
                else round(bill.precio_energia_usd_mwh, PRICE_DECIMALS),
            }
        )
    return {"fuente": _bills_source(bills), "meses": months}


def _find_meter(ctx: ChatContext, query: str) -> tuple[int, str]:
    """(medidor, nombre para mostrar) que corresponde a lo que pidió el gerente."""
    meters = {m.id: m for m in _meters(ctx)}
    by_name = {m.nombre: m.id for m in meters.values()}
    candidates: list[tuple[str, int, str]] = []  # (texto a comparar, medidor, nombre visible)
    for meter, area in _areas(ctx).items():
        if meter in by_name:
            candidates.append((area.area, by_name[meter], area.area))
    for row in _equipment(ctx):
        if row.medidor_id is None:
            continue
        candidates.append((row.nombre, row.medidor_id, row.nombre))
        if row.codigo:
            candidates.append((row.codigo, row.medidor_id, row.nombre))
    visible = list(dict.fromkeys(c[2] for c in candidates))[:MAX_LISTED_NAMES]
    for meter in meters.values():
        if meter.id is not None:
            candidates.append((meter.nombre, meter.id, meter.nombre))

    wanted = _normalize(query)
    exact = [c for c in candidates if _normalize(c[0]) == wanted]
    partial = [c for c in candidates if wanted in _normalize(c[0])]
    for found in (exact, partial):
        meters_found = {c[1] for c in found}
        if len(meters_found) == 1:
            return found[0][1], found[0][2]
        if len(meters_found) > 1:
            options = list(dict.fromkeys(c[2] for c in found))[:MAX_LISTED_NAMES]
            raise ToolFailureError(f"Hay varios con ese nombre: {', '.join(options)}.")
    raise ToolFailureError(
        f"No encontré «{query}» entre los equipos con sensor. Los que tienen sensor son: "
        f"{', '.join(visible)}."
    )


def _month_start(mes: str) -> datetime:
    return datetime(int(mes[:4]), int(mes[5:7]), 1)


def _next_month(mes: str) -> datetime:
    year, month = int(mes[:4]), int(mes[5:7])
    return datetime(year + month // 12, month % 12 + 1, 1)


def equipment_consumption(ctx: ChatContext, args: EquipmentArgs) -> dict[str, Any]:
    """consumo_equipo: energía de los contadores mensuales y uso a la vez de los
    intervalos de 15 minutos, del sensor del equipo o del área."""
    _check_month(args.desde, "desde")
    _check_month(args.hasta, "hasta")
    meter_id, name = _find_meter(ctx, args.equipo)
    rows = ctx.session.exec(
        select(MonthlyEnergy)
        .where(MonthlyEnergy.sede_id == ctx.site_id, MonthlyEnergy.medidor_id == meter_id)
        .order_by(MonthlyEnergy.mes)
    ).all()
    available = [r.mes for r in rows]
    if not available:
        raise ToolFailureError(f"No hay consumo registrado para {name}.")
    first = args.desde or available[0]
    last = args.hasta or available[-1]
    chosen = [r for r in rows if first <= r.mes <= last]
    if not chosen:
        raise ToolFailureError(
            f"No hay consumo de {name} entre esos meses. Hay datos de {_period(available)}."
        )
    months = [r.mes for r in chosen]
    known = [r.kwh for r in chosen if r.kwh is not None]
    average, peak = ctx.session.exec(
        select(func.avg(Consumption15Min.kw), func.max(Consumption15Min.kw)).where(
            Consumption15Min.sede_id == ctx.site_id,
            Consumption15Min.medidor_id == meter_id,
            Consumption15Min.ts >= _month_start(months[0]),
            Consumption15Min.ts < _next_month(months[-1]),
        )
    ).one()
    return {
        "fuente": f"Sensores de consumo, {_period(months)}",
        "equipo": name,
        "meses": months,
        "energia_kwh": round_soles(sum(known)) if known else None,
        "meses_sin_dato_de_energia": [r.mes for r in chosen if r.kwh is None],
        "promedio_kw": None if average is None else round(float(average), KW_DECIMALS),
        "maximo_kw": None if peak is None else round(float(peak), KW_DECIMALS),
    }


def list_findings(ctx: ChatContext, _args: NoArgs) -> dict[str, Any]:
    """listar_hallazgos: los de las pantallas del gerente (no los técnicos)."""
    actions = _actions(ctx)
    rows = []
    for finding in _findings(ctx):
        if finding.pantalla == Screen.TECHNICAL:
            continue
        action = actions.get(finding.id or 0)
        rows.append(
            {
                "id": finding.id,
                "tema": finding.detector,
                "titulo": finding.titulo,
                "soles_mes": _soles(finding.soles_mes),
                "certeza": finding.certeza.value,
                "pantalla": finding.pantalla.value,
                "accion": None
                if action is None
                else {
                    "urgencia": action.urgencia.value,
                    "ahorro_soles_anio": _soles(action.ahorro_soles_anio),
                },
            }
        )
    if not rows:
        raise ToolFailureError("Esta sede no tiene hallazgos.")
    return {"fuente": FINDINGS_SOURCE, "hallazgos": rows}


def _price_rise(finding: Finding) -> dict[str, Any]:
    """precio_energia: el promedio de los meses afectados frente al precio base."""
    base = finding.datos["precio_base_usd_mwh"]
    rows = finding.datos["por_mes"]
    affected = [r["precio_usd_mwh"] for r in rows if r["sube"]]
    average = sum(affected) / len(affected)
    return {
        "precio_base_usd_mwh": round(base, PRICE_DECIMALS),
        "meses_base": months_text(finding.datos["meses_base"]),
        "precio_promedio_meses_afectados_usd_mwh": round(average, PRICE_DECIMALS),
        "meses_afectados": months_text(finding.datos["meses_afectados"]),
        "veces": round(average / base, RATIO_DECIMALS),
    }


# Datos que Python deriva de un detector para que el chat no los calcule.
DERIVED: dict[str, Callable[[Finding], dict[str, Any]]] = {"precio_energia": _price_rise}


def finding_detail(ctx: ChatContext, args: FindingArgs) -> dict[str, Any]:
    """detalle_hallazgo: textos, acción, marcadores de B14 y un resumen corto de
    la evidencia (sin los puntos de las series)."""
    finding = ctx.session.get(Finding, args.id)
    if finding is None or finding.sede_id != ctx.site_id:
        raise ToolFailureError(
            "No hay un hallazgo con ese número en esta sede; usa listar_hallazgos."
        )
    action = _actions(ctx).get(finding.id or 0)
    data = HallazgoData(
        detector=finding.detector,
        pantalla=finding.pantalla,
        soles_mes=finding.soles_mes,
        certeza=finding.certeza,
        nota_certeza=finding.nota_certeza,
        evidencia=finding.evidencia,
        datos=finding.datos,
        accion=None
        if action is None
        else ActionData(
            urgencia=action.urgencia,
            que_hacer=action.que_hacer,
            quien=action.quien,
            costo=action.costo,
            ahorro_soles_anio=action.ahorro_soles_anio,
        ),
    )
    markers = catalog(data, _visible_names(ctx))
    evidence = summary(data, markers)["evidencia"]
    output: dict[str, Any] = {
        "fuente": evidence["fuente"] or FINDINGS_SOURCE,
        "id": finding.id,
        "tema": finding.detector,
        "titulo": finding.titulo,
        "explicacion": finding.explicacion,
        "soles_mes": _soles(finding.soles_mes),
        "certeza": finding.certeza.value,
        "nota_certeza": finding.nota_certeza,
        "accion": _action_view(action),
        "cifras": {key: m.texto for key, m in markers.items() if key != "accion"},
        "evidencia": evidence["resumen"],
    }
    if finding.detector in DERIVED:
        output["datos_calculados"] = DERIVED[finding.detector](finding)
    return output


def bill_charges(ctx: ChatContext, args: BillArgs) -> dict[str, Any]:
    """cargos_recibo: cada cargo del recibo del mes en S/ con IGV."""
    _check_month(args.mes, "mes")
    bills = _bills(ctx)
    bill = next((b for b in bills if b.mes == args.mes), None)
    if bill is None:
        if not bills:
            raise ToolFailureError("Esta sede todavía no tiene recibos de luz cargados.")
        raise ToolFailureError(
            f"No hay recibo de {_month_label(args.mes)}. "
            f"Hay recibos de {_period([b.mes for b in bills])}."
        )
    rate = ctx.settings.tipo_cambio
    return {
        "fuente": f"Recibo de luz de {_month_label(bill.mes)}",
        "mes": bill.mes,
        "total_soles": cost_by_type(bill, rate).rounded().total,
        "energia_kwh": None if bill.energia_mwh is None else round_soles(bill.energia_mwh * 1000),
        "precio_usd_mwh": None
        if bill.precio_energia_usd_mwh is None
        else round(bill.precio_energia_usd_mwh, PRICE_DECIMALS),
        "cargos": [
            {
                "concepto": c.concepto,
                "tipo": c.categoria.value,
                "soles_con_igv": round_soles(charge_in_soles(c, rate)),
                "cantidad": c.cantidad,
                "unidad": c.unidad,
                "precio_unitario": c.precio_unitario,
                "moneda": c.moneda.value,
            }
            for c in bill.cargos
        ],
    }


# --- Registro -------------------------------------------------------------------------


@dataclass(frozen=True)
class Tool:
    spec: ToolSpec
    args: type[NoArgs]
    run: Callable[[ChatContext, Any], dict[str, Any]]


def _spec(name: str, description: str, properties: dict[str, Any] | None = None) -> ToolSpec:
    parameters: dict[str, Any] = {"type": "object", "properties": properties or {}}
    required = [k for k, v in (properties or {}).items() if not v.pop("_optional", False)]
    if required:
        parameters["required"] = required
    return ToolSpec(name=name, description=description, parameters=parameters)


MONTH_PARAM = "Mes en formato AAAA-MM (año de cuatro cifras, guion y mes de dos cifras)."

TOOLS: dict[str, Tool] = {
    tool.spec.name: tool
    for tool in (
        Tool(
            _spec(
                "resumen_sede",
                "Resumen de la sede: periodo con recibos, gasto total y promedio al mes en "
                "soles, cuánto se puede recuperar al año y cuántas fallas hay.",
            ),
            NoArgs,
            site_summary,
        ),
        Tool(
            _spec(
                "gasto_por_area",
                "Gasto promedio al mes en soles de cada área de la sede (por ejemplo, el "
                "aire acondicionado) y su porcentaje del total.",
            ),
            NoArgs,
            spend_by_area,
        ),
        Tool(
            _spec(
                "gasto_por_mes",
                "Por cada recibo: gasto en soles por tipo (electricidad, demanda, multas, "
                "otros y total), electricidad usada en kWh y precio de la energía en USD/MWh.",
            ),
            NoArgs,
            spend_by_month,
        ),
        Tool(
            _spec(
                "consumo_equipo",
                "Consumo de un equipo, tablero o área con sensor: electricidad total en kWh "
                "y uso a la vez promedio y máximo en kW entre dos meses.",
                {
                    "equipo": {
                        "type": "string",
                        "description": "Nombre del equipo, tablero o área, como lo dijo.",
                    },
                    "desde": {"type": "string", "description": MONTH_PARAM, "_optional": True},
                    "hasta": {"type": "string", "description": MONTH_PARAM, "_optional": True},
                },
            ),
            EquipmentArgs,
            equipment_consumption,
        ),
        Tool(
            _spec(
                "listar_hallazgos",
                "Lista de hallazgos de la sede (problemas y oportunidades) con su número, "
                "título, monto al mes en soles, certeza y la urgencia y ahorro de su acción.",
            ),
            NoArgs,
            list_findings,
        ),
        Tool(
            _spec(
                "detalle_hallazgo",
                "Detalle de un hallazgo por su número: explicación, certeza, qué hacer, quién, "
                "costo, ahorro, cifras clave y resumen de la evidencia.",
                {"id": {"type": "integer", "description": "Número del hallazgo."}},
            ),
            FindingArgs,
            finding_detail,
        ),
        Tool(
            _spec(
                "cargos_recibo",
                "Cargos del recibo de luz de un mes, cada uno en soles con IGV, y el total.",
                {"mes": {"type": "string", "description": MONTH_PARAM}},
            ),
            BillArgs,
            bill_charges,
        ),
    )
}


def tool_specs() -> list[ToolSpec]:
    return [tool.spec for tool in TOOLS.values()]


def run_tool(ctx: ChatContext, call: ToolCall) -> ToolRun:
    """Ejecuta una herramienta. Nunca lanza: un problema vuelve como error simple."""
    tool = TOOLS.get(call.name)
    try:
        if tool is None:
            raise ToolFailureError(MSG_UNKNOWN_TOOL)
        try:
            args = tool.args.model_validate(call.arguments)
        except ValidationError:
            raise ToolFailureError(MSG_BAD_ARGUMENTS) from None
        output = tool.run(ctx, args)
        is_error = False
    except ToolFailureError as failure:
        output, is_error = {"error": failure.message}, True
    except Exception:
        logger.exception("La herramienta %s falló", call.name)
        output, is_error = {"error": MSG_TOOL_FAILED}, True
    logger.info("Chat: herramienta %s (%s)", call.name, "error" if is_error else "ok")
    content = json.dumps(output, ensure_ascii=False)
    return ToolRun(
        ToolResult(call_id=call.id, name=call.name, content=content, is_error=is_error), output
    )
