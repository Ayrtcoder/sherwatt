"""Herramientas del chat (B16) con la sede de demo: cifras de Python, iguales a las pantallas."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from sqlmodel import Session

from app.models import Site
from app.services.agents.chat_tools import TOOLS, ChatContext, ToolRun, run_tool, tool_specs
from app.services.agents.llm import ToolCall
from tests.chat_demo import demo_engine
from tests.test_api_sedes import example


@pytest.fixture(scope="module")
def ctx(tmp_path_factory: pytest.TempPathFactory) -> Iterator[ChatContext]:
    engine, settings = demo_engine(tmp_path_factory.mktemp("chat_tools"))
    with Session(engine) as session:
        site = session.get(Site, 1)
        assert site is not None
        yield ChatContext(session, site, settings)
    engine.dispose()


def call(ctx: ChatContext, name: str, **arguments: Any) -> ToolRun:
    return run_tool(ctx, ToolCall(id="1", name=name, arguments=arguments))


def ok(ctx: ChatContext, name: str, **arguments: Any) -> dict[str, Any]:
    run = call(ctx, name, **arguments)
    assert not run.result.is_error, run.output
    assert json.loads(run.result.content) == run.output
    assert run.output["fuente"]
    return run.output


def error(ctx: ChatContext, name: str, **arguments: Any) -> str:
    run = call(ctx, name, **arguments)
    assert run.result.is_error
    assert run.source is None
    return run.output["error"]


def test_the_seven_tools_of_the_design() -> None:
    assert [s.name for s in tool_specs()] == [
        "resumen_sede",
        "gasto_por_area",
        "gasto_por_mes",
        "consumo_equipo",
        "listar_hallazgos",
        "detalle_hallazgo",
        "cargos_recibo",
    ]
    assert TOOLS["cargos_recibo"].spec.parameters["required"] == ["mes"]
    assert TOOLS["consumo_equipo"].spec.parameters["required"] == ["equipo"]
    assert "required" not in TOOLS["resumen_sede"].spec.parameters


def test_site_summary_matches_screens(ctx: ChatContext) -> None:
    out = ok(ctx, "resumen_sede")
    [sede] = example("sedes.json")
    plata = example("plata.json")
    assert out["gasto_total_periodo_soles"] == plata["total_periodo"]
    assert out["gasto_mensual_promedio_soles"] == sede["gasto_mensual_promedio"]
    assert out["recuperable_al_anio_soles"] == sede["recuperable_anio"]
    assert out["fallas_encontradas"] == sede["fallas"]
    assert out["fuente"] == "Recibos de luz, abril a septiembre de 2026"


def test_spend_by_area_matches_plata(ctx: ChatContext) -> None:
    out = ok(ctx, "gasto_por_area")
    expected = [
        {k: a[k] for k in ("area", "soles_mes", "porcentaje")}
        for a in example("plata.json")["por_area"]
    ]
    assert out["areas"] == expected
    assert out["es_estimado"] is True


def test_spend_by_month_has_ca42_prices(ctx: ChatContext) -> None:
    out = ok(ctx, "gasto_por_mes")
    assert [m["precio_usd_mwh"] for m in out["meses"]] == [
        38.59,
        39.15,
        39.2,
        103.85,
        110.67,
        127.52,
    ]
    assert [m["total_soles"] for m in out["meses"]] == [
        m["total"] for m in example("plata.json")["por_mes"]
    ]
    # Septiembre: menos electricidad usada que en agosto, pero más cara.
    assert out["meses"][5]["energia_kwh"] < out["meses"][4]["energia_kwh"]


def test_price_finding_detail_brings_derived_numbers(ctx: ChatContext) -> None:
    out = ok(ctx, "detalle_hallazgo", id=2)
    assert out["datos_calculados"] == {
        "precio_base_usd_mwh": 38.98,
        "meses_base": "abril, mayo y junio",
        "precio_promedio_meses_afectados_usd_mwh": 114.01,
        "meses_afectados": "julio, agosto y septiembre",
        "veces": 2.9,
    }
    assert out["soles_mes"] == 67108
    assert out["certeza"] == "confirmado"
    assert out["accion"]["quien"]
    # Resumen corto de la evidencia, nunca los puntos de las series.
    assert isinstance(out["evidencia"], str)
    assert "puntos" not in json.dumps(out) and "series" not in json.dumps(out)


def test_finding_list_skips_technical_screen(ctx: ChatContext) -> None:
    out = ok(ctx, "listar_hallazgos")
    ids = [h["id"] for h in out["hallazgos"]]
    assert ids == list(range(1, 13))
    by_id = {h["id"]: h for h in out["hallazgos"]}
    assert by_id[6]["accion"]["ahorro_soles_anio"] == 28985


def test_bill_charges_in_soles_with_igv(ctx: ChatContext) -> None:
    april = ok(ctx, "cargos_recibo", mes="2026-04")
    vad = next(c for c in april["cargos"] if c["concepto"] == "VAD - Horas Punta")
    assert vad["soles_con_igv"] == 11643  # 11 642,77 en evidencia_recibo.json
    september = ok(ctx, "cargos_recibo", mes="2026-09")
    assert september["total_soles"] == example("plata.json")["por_mes"][5]["total"]
    assert september["fuente"] == "Recibo de luz de septiembre de 2026"


def test_equipment_consumption_by_area_or_plan_name(ctx: ChatContext) -> None:
    area = ok(ctx, "consumo_equipo", equipo="aire acondicionado")
    assert area["equipo"] == "Aire acondicionado"
    assert area["maximo_kw"] == 393.9  # máximo de 15 minutos (evidencia_plano.json)
    one = ok(ctx, "consumo_equipo", equipo="Equipo de frío 1", desde="2026-09", hasta="2026-09")
    assert one["meses"] == ["2026-09"]
    assert one["fuente"] == "Sensores de consumo, septiembre de 2026"
    assert ok(ctx, "consumo_equipo", equipo="Chiller 1")["equipo"] == "Equipo de frío 1"


def test_missing_data_is_a_simple_error(ctx: ChatContext) -> None:
    assert error(ctx, "cargos_recibo", mes="2025-12") == (
        "No hay recibo de diciembre de 2025. Hay recibos de abril a septiembre de 2026."
    )
    assert "AAAA-MM" in error(ctx, "cargos_recibo", mes="septiembre")
    assert "Los que tienen sensor son: Aire acondicionado" in error(
        ctx, "consumo_equipo", equipo="cocina"
    )
    assert "Hay varios" in error(ctx, "consumo_equipo", equipo="equipo de frío")
    assert "listar_hallazgos" in error(ctx, "detalle_hallazgo", id=99)
    assert error(ctx, "detalle_hallazgo", id="dos") == "Los datos de la consulta no son válidos."
    assert error(ctx, "no_existe") == "Esa consulta no existe."
