"""B14 con datos de otra sede, respuestas grabadas y sin proveedor real."""

import json
import logging
import shutil
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import BaseModel
from sqlmodel import Session, select

from app import config
from app.config import BACKEND_DIR, Settings
from app.db import build_engine
from app.models import Action, Finding, Site
from app.services import demo_loader
from app.services.agents.advisor import advise_site, read_candidate, render, sources_for
from app.services.agents.advisor_context import VisibleNames
from app.services.agents.clarity_reviewer import Draft, TextError
from app.services.agents.llm import Message
from app.services.detectors.base import HallazgoData
from scripts import cargar_demo, redactar_textos
from tests.test_api_sedes import make_client

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "textos_respuestas.json"


@pytest.fixture
def recording() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture
def findings() -> list[HallazgoData]:
    facts = dict(
        pantalla="fallas",
        certeza="confirmado",
        evidencia={"fuente": "Recibo"},
        datos={},
        soles_mes=112.5,
    )
    return [
        HallazgoData(
            **facts,
            detector="multa",
            accion={"urgencia": "ya", "que_hacer": "Revisa el equipo.", "quien": "Mantenimiento"},
        ),
        HallazgoData(**(facts | {"certeza": "probable", "soles_mes": None}), detector="cobro_vad"),
    ]


class RecordedClient:
    def __init__(self, replies: list[list[dict]]) -> None:
        self.replies = iter(replies)
        self.calls = []

    def complete(
        self, system: str, messages: list[Message], response_model: type[BaseModel]
    ) -> SimpleNamespace:
        rows = json.loads(messages[0].text)
        keys = {row["clave"]: row["clave"] for row in rows}
        assert all("hechos" not in row and "series" not in row["evidencia"] for row in rows)
        self.calls.append(list(keys))
        reply = [row | {"clave": keys[row["clave"]]} for row in next(self.replies)]
        return SimpleNamespace(parsed=response_model(hallazgos=reply))


def test_review_only_observed(findings: list[HallazgoData], recording: dict[str, Any]) -> None:
    client = RecordedClient(
        [
            recording["asesor"],
            [recording["revisor"][0], recording["observacion"]],
            [recording["correccion"]],
            [recording["revisor"][1]],
        ]
    )
    candidate = advise_site(findings, client)
    assert candidate.aprobado
    assert client.calls == [["multa", "cobro_vad"]] * 2 + [["cobro_vad"]] * 2


@pytest.mark.parametrize(
    "title",
    [
        "Pierdes S/ 99",
        "Pagas tres soles",
        "Revisa a las 18:00",
        "Paga USD",
        "Revisa el kVAr",
        "El VAD sube",
        "Revisa HVAC",
        "Revisa UMA",
        "Usas kW",
        "Revisa ABC",
        "Pagas {ahorro_anual}",
        "Pagas {monto_mensual} USD",
        "Pagas {monto_mensual} al año",
    ],
)
def test_rejects_invalid_title(
    findings: list[HallazgoData], recording: dict[str, Any], title: str
) -> None:
    source = next(iter(sources_for(findings).values()))
    draft = Draft(**(recording["asesor"][0] | {"titulo": title + " {monto_mensual}"}))
    with pytest.raises(TextError):
        render(draft, source)


def test_invalid_number_goes_back_to_advisor(
    findings: list[HallazgoData], recording: dict[str, Any]
) -> None:
    client = RecordedClient(
        [
            [recording["asesor"][0] | {"explicacion": "Pagas 123."}],
            recording["asesor"][:1],
            recording["revisor"][:1],
        ]
    )
    result = advise_site(findings[:1], client)
    assert result.aprobado and len(client.calls) == 3


def test_incomplete_batch_retries_only_missing_finding(
    findings: list[HallazgoData], recording: dict[str, Any]
) -> None:
    client = RecordedClient(
        [
            recording["asesor"][:1],
            recording["revisor"][:1],
            recording["asesor"][1:],
            recording["revisor"][1:],
        ]
    )
    assert advise_site(findings, client).aprobado
    assert client.calls == [["multa", "cobro_vad"], ["multa"], ["cobro_vad"], ["cobro_vad"]]


def test_known_cost_and_acronym(findings: list[HallazgoData], recording: dict[str, Any]) -> None:
    findings[0].accion.costo = "S/ 350"
    source = next(iter(sources_for(findings).values()))
    draft = Draft(
        **(
            recording["asesor"][0]
            | {
                "explicacion": "Está pendiente revisar el impuesto general a las ventas (IGV).",
            }
        )
    )
    assert render(draft, source)["costo"] == "S/ 350"
    assert "costo" not in Draft.model_fields


def test_missing_certainty_or_evidence(findings: list[HallazgoData]) -> None:
    for change in ({"certeza": None}, {"evidencia": {}}):
        with pytest.raises(ValueError):
            sources_for([findings[0].model_copy(update=change)])


def test_approval_cache_and_tariff(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    findings: list[HallazgoData],
    recording: dict[str, Any],
) -> None:
    candidate = advise_site(findings, RecordedClient([recording["asesor"], recording["revisor"]]))
    candidate.ediciones_manuales = {"multa": ["titulo"]}
    candidate.huellas_recalculadas = {"multa": "Solo cambió la evidencia."}
    path = tmp_path / "textos.json"
    redactar_textos.write_candidate(path, candidate)
    loaded, texts = read_candidate(path, list(reversed(findings)))
    assert loaded.ediciones_manuales == {"multa": ["titulo"]}
    assert loaded.huellas_recalculadas == {"multa": "Solo cambió la evidencia."}
    assert texts[1]["explicacion"] == "El recibo muestra S/ 113 al mes."
    assert texts[1]["costo"] is None
    assert f"{config.HORA_PUNTA_INICIO}:00" in texts[0]["explicacion"]
    monkeypatch.setattr(config, "HORA_PUNTA_INICIO", config.HORA_PUNTA_INICIO - 1)
    with pytest.raises(TextError, match="desactualizados"):
        read_candidate(path, findings)


def test_generation_replacement_and_demo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    findings: list[HallazgoData],
    recording: dict[str, Any],
) -> None:
    folder = tmp_path / "procesado" / "prueba"
    shutil.copytree(
        BACKEND_DIR.parent / "data/procesado/salaverry",
        folder,
        ignore=shutil.ignore_patterns("textos.json"),
    )
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        database_url=f"sqlite:///{(tmp_path / 'demo.db').as_posix()}",
    )
    monkeypatch.setattr(redactar_textos, "run_all", lambda ctx: findings)
    monkeypatch.setattr(demo_loader, "run_all", lambda ctx: findings)
    engine = build_engine(settings.database_url)
    with caplog.at_level(logging.WARNING):
        cargar_demo.load_demo(engine, settings)
    assert "Falta textos.json" in caplog.text
    with Session(engine) as session:
        action = session.exec(select(Action)).one()
        assert (action.que_hacer, action.quien, action.costo) == (
            "Revisa el equipo.",
            "Mantenimiento",
            None,
        )
        assert all(
            f.titulo is None and f.explicacion is None for f in session.exec(select(Finding))
        )
    args = ["--sede", folder.name, "--proveedor", "claude", "--modelo", "claude-sonnet-5-5"]
    client = RecordedClient([recording["asesor"], recording["revisor"]])

    def recorded_client(settings: Settings, **options: str) -> RecordedClient:
        assert options == {"provider": "claude", "model": "claude-sonnet-5-5"}
        return client

    monkeypatch.setattr(redactar_textos, "get_llm_client", recorded_client)
    assert redactar_textos.main(args, settings) == 0
    assert redactar_textos.main([*args, "--reemplazar"], settings) == 0
    approved = (folder / "textos.json").read_bytes()
    cargar_demo.load_demo(engine, settings, reset=True)
    with make_client(engine, settings) as api:
        assert (
            api.get("/api/v1/sedes/1/fallas").json()[0]["titulo"]
            == "Pagas S/ 113 al mes por desperdicio"
        )
        action = api.get("/api/v1/sedes/1/acciones").json()[0]
        assert action["que_hacer"] == recording["asesor"][0]["que_hacer"]
        assert action["quien"] == "Mantenimiento" and action["costo"] is None
    with Session(engine) as session:
        assert (
            session.exec(select(Finding)).first().explicacion == "El recibo muestra S/ 113 al mes."
        )
        assert session.exec(select(Action)).one().que_hacer == recording["asesor"][0]["que_hacer"]
    client = RecordedClient(
        [recording["asesor"], [recording["revisor"][0], recording["observacion"]]]
        + [[recording["correccion"]], [recording["observacion"]]] * 2
    )
    assert redactar_textos.main(args, settings) == 1
    assert len(client.calls) == 6
    candidate = json.loads((tmp_path / "crudo/asesor/prueba/textos.json").read_bytes())
    assert not candidate["aprobado"]
    assert list(candidate["problemas"].values()) == [recording["observacion"]["problemas"]]
    assert redactar_textos.main([*args, "--reemplazar"], settings) == 1
    assert (folder / "textos.json").read_bytes() == approved
    incomplete = json.loads(approved)
    incomplete["textos"].pop()
    (folder / "textos.json").write_text(json.dumps(incomplete), encoding="utf-8")
    with pytest.raises(TextError, match="faltantes"):
        cargar_demo.load_demo(engine, settings, reset=True)
    with Session(engine) as session:
        assert session.exec(select(Site)).first() is None
    engine.dispose()


def test_catalog_names_amounts_and_evidence(findings: list[HallazgoData]) -> None:
    f = findings[0].model_copy(
        update={
            "detector": "causa_horario_caro",
            "soles_mes": 12345.5,
            "datos": {
                "medidor": "RAW-17",
                "tablero": "X-7",
                "general_principal": "AREA-8",
                "parte_promedio": 45.5,
            },
            "evidencia": {"fuente": "Sensores", "series": [{"puntos": ["secret-series"]}]},
        }
    )
    names = VisibleNames(
        {"RAW-17": "Equipo de frío 17", "X-7": "Tablero de frío 7"}, {"AREA-8": "Zona de frío 8"}
    )
    src = sources_for([f], names)[f.detector]
    msg = src.message(f.detector)
    assert not any(raw in json.dumps(msg) for raw in ["secret-series", "RAW-17", "X-7", "AREA-8"])
    assert msg["marcadores"]["parte_area"]["texto"] == "46 %"
    draft = Draft(
        clave=f.detector,
        titulo="{area} te cuesta {monto_mensual}",
        explicacion="Usas más electricidad entre {horario_punta}.",
        que_hacer="Revisa {area}.",
    )
    fields = render(draft, src)
    assert fields["titulo"] == "Zona de frío 8 te cuesta S/ 12 346 al mes"
    assert fields["que_hacer"] == "Revisa zona de frío 8."
    assert "equipo" not in src.markers and "tablero" not in src.markers
    assert f"entre {config.HORA_PUNTA_INICIO}:00 y " in fields["explicacion"]
    for invalid in [
        "Tu sobrecosto es {monto_mensual}",
        "Pagas de más {monto_mensual}",
        "Chiller cuesta {monto_mensual}",
    ]:
        with pytest.raises(TextError):
            render(draft.model_copy(update={"titulo": invalid}), src)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("titulo", "Revisa el contrato"),
        ("titulo", "Estimar el gasto de {monto_mensual}"),
        ("explicacion", "Tu recibo de de luz cambió."),
        ("explicacion", "Tu equipo trabaja en en la tienda."),
        ("explicacion", "Se confirma que debes revisar el equipo."),
        ("explicacion", "El equipo concentra la mayor parte del gasto."),
        ("explicacion", "Revisa el consumo. Consulta el recibo. Llama a mantenimiento."),
        ("explicacion", "Probablemente te conviene revisar el equipo."),
        ("que_hacer", "Revisa el factor de potencia."),
        ("que_hacer", "Revisa el banco de condensadores."),
    ],
)
def test_editorial_rules(
    field: str, value: str, findings: list[HallazgoData], recording: dict[str, Any]
) -> None:
    source = sources_for(findings)["multa"]
    draft = Draft(**(recording["asesor"][0] | {field: value}))
    with pytest.raises(TextError):
        render(draft, source)


def test_off_peak_and_percentage_denominator(findings: list[HallazgoData]) -> None:
    finding = findings[0]
    finding.detector = "limite_contrato"
    finding.datos = {"cerca_del_limite": [{"horario": "fuera_punta", "porcentaje": 99}]}
    markers = sources_for([finding])[finding.detector].markers
    assert "horario_punta" not in markers
    assert "fuera del horario caro" in markers["uso_del_limite"].significado
    finding.detector = "reparto_por_area"
    finding.datos = {"por_area": [{"area": "Sala", "porcentaje": 41}]}
    markers = sources_for([finding])[finding.detector].markers
    assert "horario_punta" not in markers
    assert "gasto total de la sede" in markers["parte_area"].significado


def test_recorded_pair_and_case(findings: list[HallazgoData], recording: dict[str, Any]) -> None:
    f = findings[0]
    f.detector = "equipos_en_paralelo"
    f.soles_mes = None
    f.datos = {"nombres": ["equipo de frío A", "Equipo de frío B"], "tablero": "TD-A1"}
    names = VisibleNames({"TD-A1": "TD-A1"})
    rows = [recording["par"]]
    client = RecordedClient([rows, [{"clave": f.detector, "problemas": []}]])
    candidate = advise_site([f], client, names)
    assert candidate.aprobado
    draft = candidate.textos[0]
    source = sources_for([f], names)[f.detector]
    result = render(draft, source)
    assert result["titulo"] == "Equipo de frío A y equipo de frío B trabajan juntos"
    assert result["que_hacer"] == "Revisa TD-A1. Equipo de frío B sigue encendido."
    for invalid in ("En los dos meses subió el consumo.", "Los dos funcionan."):
        with pytest.raises(TextError):
            render(draft.model_copy(update={"titulo": invalid}), source)
