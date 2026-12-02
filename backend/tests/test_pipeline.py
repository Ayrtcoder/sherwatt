"""B15: procesamiento de una sede subida, por etapas, con caché y errores simples.

Sin IA real: los lectores y el asesor se reemplazan por respuestas grabadas
(la lectura del plano, los recibos y los textos ya verificados de la demo).
"""

import io
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from app.config import Settings
from app.models import Finding, Site, SiteStage, SiteStatus
from app.services import pipeline
from app.services.agents.advisor import Candidate
from app.services.agents.llm import MSG_BILLING, LLMClient, LLMError, TokenUsage
from app.services.agents.plan_reader import PlanReading
from app.services.billing.processed import load_bills
from app.services.fingerprints import load_fingerprints, save_fingerprints
from app.services.ingestion.reader import MSG_ZIP_WITHOUT_CSV
from app.services.plan.processed import load_plan
from app.services.site_folder import site_folder
from tests.agents.fakes import FakeClient
from tests.pipeline_helpers import (
    DEMO,
    Upload,
    UploadSet,
    demo_data_dir,
    make_engine,
    make_settings,
    register,
    sha,
    upload_site,
    uploads,
)


@dataclass
class Calls:
    """Llamadas a los agentes (grabados) y etapas por las que pasó la sede."""

    plan: list[list[str]] = field(default_factory=list)
    bills: list[str] = field(default_factory=list)
    texts: int = 0
    stages: list[SiteStage] = field(default_factory=list)


def _no_ai() -> LLMClient:
    raise AssertionError("Con caché no se debe crear ningún cliente de IA.")


NO_AI = pipeline.Clients(plan=_no_ai, bills=_no_ai, texts=_no_ai)
FAKE = pipeline.Clients(plan=FakeClient, bills=FakeClient, texts=FakeClient)


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Calls:
    """Reemplaza los agentes por respuestas grabadas de la demo y anota cada llamada."""
    record = Calls()
    plan = load_plan(DEMO)
    assert plan is not None
    bills = sorted(load_bills(DEMO), key=lambda b: b.mes)
    candidate = Candidate.model_validate_json((DEMO / "textos.json").read_bytes())

    def read_plan_sheets(sheets: list[Any], client: LLMClient) -> PlanReading:
        record.plan.append([s.archivo for s in sheets])
        return PlanReading(plan.lectura, "fake", "modelo-falso", [], [])

    def read_bill(pdf: bytes, client: LLMClient, source: str) -> SimpleNamespace:
        """ "recibo <i>.pdf" → el recibo i de la demo (por orden de mes)."""
        record.bills.append(source)
        usage = TokenUsage(input_tokens=1, output_tokens=1, cost_usd=0.01)
        index = int(source.removeprefix("recibo ").removesuffix(".pdf"))
        return SimpleNamespace(bill=bills[index], usage=usage)

    def advise_site(findings: list[Any], client: LLMClient, names: Any) -> Candidate:
        record.texts += 1
        return candidate

    original_stage = pipeline._set_stage

    def set_stage(engine: Engine, site_id: int, stage: SiteStage) -> None:
        record.stages.append(stage)
        original_stage(engine, site_id, stage)

    monkeypatch.setattr(pipeline, "read_plan_sheets", read_plan_sheets)
    monkeypatch.setattr(pipeline, "read_bill", read_bill)
    monkeypatch.setattr(pipeline, "advise_site", advise_site)
    monkeypatch.setattr(pipeline, "_set_stage", set_stage)
    return record


@dataclass
class World:
    settings: Settings
    engine: Engine
    files: UploadSet


@pytest.fixture
def world(tmp_path: Path) -> World:
    data_dir = demo_data_dir(tmp_path, with_texts=False)
    settings = make_settings(tmp_path, data_dir)
    engine = make_engine(settings)
    yield World(settings, engine, uploads())
    engine.dispose()


def run(world: World, clients: pipeline.Clients, files: UploadSet | None = None) -> Site:
    site_id = upload_site(world.engine, world.settings, files or world.files)
    pipeline.run_pipeline(world.engine, world.settings, site_id, clients)
    with Session(world.engine) as session:
        site = session.get(Site, site_id)
        assert site is not None
        return site


def findings(world: World, site_id: int) -> list[Finding]:
    with Session(world.engine) as session:
        return list(session.exec(select(Finding).where(Finding.sede_id == site_id)).all())


# --- Camino completo -------------------------------------------------------------------


def test_new_files_go_through_every_stage_and_then_hit_the_cache(
    world: World, calls: Calls
) -> None:
    """Primera vez: plano, recibos y textos van a los agentes (consumo desde la
    caché para que sea rápido). Segunda vez con los mismos archivos: 0 llamadas."""
    register(world.settings.data_dir, world.files, plano=False, recibos=False)
    site = run(world, FAKE)
    assert site.estado == SiteStatus.READY, site.error
    assert site.etapa == SiteStage.DONE and site.error is None
    assert calls.stages == [
        SiteStage.CONSUMPTION,
        SiteStage.PLAN,
        SiteStage.BILLS,
        SiteStage.ANALYSIS,
        SiteStage.TEXTS,
    ]
    # El lector recibe cada lámina con el nombre original (PDF e imagen).
    assert calls.plan == [["lamina 1.pdf", "lamina 2.png"]]
    assert calls.bills == [u.filename for u in world.files.recibos]
    assert calls.texts == 1
    saved = findings(world, site.id or 0)
    assert len(saved) == 13 and all(f.titulo for f in saved)

    folder = site_folder(world.settings.data_dir, site.carpeta or "")
    fingerprints = load_fingerprints(folder)
    assert fingerprints is not None
    assert fingerprints.consumo == sha(world.files.consumo)
    assert fingerprints.plano == sorted(sha(u) for u in world.files.plano)
    months = [b.mes for b in sorted(load_bills(DEMO), key=lambda b: b.mes)]
    assert list(fingerprints.recibos.values()) == months
    assert (folder / "textos.json").exists()

    again = run(world, NO_AI)
    assert again.estado == SiteStatus.READY, again.error
    assert (len(calls.plan), len(calls.bills), calls.texts) == (1, len(months), 1)
    assert [f.titulo for f in findings(world, again.id or 0)] == [f.titulo for f in saved]


def test_only_new_bills_go_to_the_reader(world: World, calls: Calls) -> None:
    register(world.settings.data_dir, world.files)
    demo = world.settings.data_dir / "procesado" / "salaverry"
    fingerprints = load_fingerprints(demo)
    assert fingerprints is not None
    new = world.files.recibos[-1]
    fingerprints.recibos.pop(sha(new))
    save_fingerprints(fingerprints, demo)
    site = run(world, FAKE)
    assert site.estado == SiteStatus.READY, site.error
    assert calls.bills == [new.filename]
    assert calls.plan == []


def test_texts_failure_leaves_the_site_ready_with_base_texts(world: World) -> None:
    """La IA de textos falla (cliente sin saldo): la sede queda lista sin textos."""
    register(world.settings.data_dir, world.files)
    clients = pipeline.Clients(
        plan=_no_ai, bills=_no_ai, texts=lambda: FakeClient(LLMError(MSG_BILLING))
    )
    site = run(world, clients)
    assert site.estado == SiteStatus.READY and site.error is None
    saved = findings(world, site.id or 0)
    assert saved and all(f.titulo is None and f.explicacion is None for f in saved)


# --- Errores en lenguaje simple ------------------------------------------------------------


def _zip(name: str, content: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, content)
    return buffer.getvalue()


def test_zip_without_csv(world: World, calls: Calls) -> None:
    """CA2.2."""
    files = UploadSet(
        Upload("consumo.zip", _zip("leeme.txt", b"hola")), world.files.plano, world.files.recibos
    )
    site = run(world, NO_AI, files)
    assert site.estado == SiteStatus.ERROR
    assert site.etapa == SiteStage.CONSUMPTION
    assert site.error == f"Consumo: {MSG_ZIP_WITHOUT_CSV}"
    assert findings(world, site.id or 0) == []


def test_csv_with_another_format(world: World, calls: Calls) -> None:
    files = UploadSet(
        Upload("otro.csv", b"fecha;valor\n2026-01-01;3\n"), world.files.plano, world.files.recibos
    )
    site = run(world, NO_AI, files)
    assert site.estado == SiteStatus.ERROR
    assert site.error is not None
    assert site.error.startswith("Consumo: Al archivo de consumo le faltan estas columnas: Fecha")


def test_damaged_bill_names_the_file(world: World) -> None:
    """El lector de recibos real rechaza el PDF antes de llamar a la IA."""
    register(world.settings.data_dir, world.files, recibos=False)
    broken = Upload("marzo.pdf", b"%PDF-1.7 roto")
    files = UploadSet(world.files.consumo, world.files.plano, [broken])
    site = run(world, FAKE, files)
    assert site.estado == SiteStatus.ERROR
    assert site.etapa == SiteStage.BILLS
    assert site.error == "Recibos: marzo.pdf: El archivo no es un PDF válido o está dañado."


def test_ai_without_balance(world: World) -> None:
    """La IA sin saldo: el lector de plano real recibe el error del cliente."""
    register(world.settings.data_dir, world.files, plano=False)
    clients = pipeline.Clients(
        plan=lambda: FakeClient(LLMError(MSG_BILLING)), bills=_no_ai, texts=_no_ai
    )
    site = run(world, clients)
    assert site.estado == SiteStatus.ERROR
    assert site.etapa == SiteStage.PLAN
    assert site.error == f"Plano: {MSG_BILLING}"


def test_unexpected_error_hides_the_trace(
    world: World, calls: Calls, monkeypatch: pytest.MonkeyPatch
) -> None:
    register(world.settings.data_dir, world.files)

    def boom(*_: Any) -> None:
        raise RuntimeError("KeyError: 'kw' en detectors/x.py línea 12")

    monkeypatch.setattr(pipeline, "analyze_site", boom)
    site = run(world, NO_AI)
    assert site.estado == SiteStatus.ERROR
    assert site.etapa == SiteStage.ANALYSIS
    assert site.error == "Ocurrió un error inesperado en la etapa análisis. Intenta de nuevo."


def test_restart_marks_processing_sites_as_error(world: World) -> None:
    site_id = upload_site(world.engine, world.settings, world.files)
    assert pipeline.mark_interrupted(world.engine) == 1
    with Session(world.engine) as session:
        site = session.get(Site, site_id)
        assert site is not None
        assert site.estado == SiteStatus.ERROR
        assert site.error == pipeline.MSG_INTERRUPTED
    # Ya no se procesa: su tarea en segundo plano no existe.
    pipeline.run_pipeline(world.engine, world.settings, site_id, NO_AI)
    assert pipeline.mark_interrupted(world.engine) == 0
