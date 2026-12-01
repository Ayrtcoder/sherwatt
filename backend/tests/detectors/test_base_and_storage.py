"""Base de los detectores, reglas de borde y guardado en la base (B9)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from app.config import BACKEND_DIR
from app.db import build_engine, create_tables
from app.models import Action, Finding, Site
from app.models.enums import FindingCertainty, Screen, Urgency
from app.services.agents.bill_reader import drop_zero_charges
from app.services.billing.processed import BILLS_FILE, load_bills, save_bills
from app.services.detectors import ActionData, HallazgoData, SedeContext, run_all
from app.services.detectors.base import month_name, period_text
from app.services.detectors.precio_energia import PrecioEnergia
from app.services.detectors.storage import save_findings
from scripts.leer_recibos import compare_bills
from tests.billing.reference import reference_bills

PROCESSED_DIR = BACKEND_DIR.parent / "data" / "procesado" / "salaverry"


def _finding(**changes: object) -> HallazgoData:
    values: dict = {
        "detector": "prueba",
        "pantalla": Screen.MONEY,
        "soles_mes": 10.0,
        "certeza": FindingCertainty.CONFIRMED,
        "evidencia": {"tipo": "barras", "series": [{"nombre": "a", "puntos": []}]},
        "datos": {"x": 1},
    }
    values.update(changes)
    return HallazgoData(**values)


# --- recibos.json (escrito por el lector, B7) ----------------------------------------


def test_bills_file_matches_reference_where_it_must() -> None:
    """recibos.json lo escribe el lector (B7) y cumple el criterio de B7 frente a
    recibos_referencia.json: monto, categoría y lleva_igv de cada cargo, totales,
    subtotales y fechas exactos. Se aceptan el texto del concepto, cantidad,
    unidad o precio impresos donde la referencia tiene null, y el proveedor."""
    reference = {b.mes: drop_zero_charges(b) for b in reference_bills()}
    rows = compare_bills(load_bills(PROCESSED_DIR), [reference])
    assert [r for r in rows if not r.expected] == []


def test_bills_file_round_trip(tmp_path: Path) -> None:
    """El formato del archivo es estable: leer y volver a guardar da los mismos bytes."""
    save_bills(load_bills(PROCESSED_DIR), tmp_path)
    assert (tmp_path / BILLS_FILE).read_bytes() == (PROCESSED_DIR / BILLS_FILE).read_bytes()


# --- HallazgoData ---------------------------------------------------------------------


@pytest.mark.parametrize("evidence", [{}, None])
def test_finding_without_evidence_is_rejected(evidence: object) -> None:
    with pytest.raises(ValidationError):
        _finding(evidencia=evidence)


def test_finding_amount_can_be_empty() -> None:
    assert _finding(soles_mes=None).soles_mes is None


# --- Guardado -------------------------------------------------------------------------


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = build_engine(f"sqlite:///{tmp_path / 'prueba.db'}")
    create_tables(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def site_id(engine: Engine) -> int:
    with Session(engine) as session:
        site = Site(nombre="Sede de prueba")
        session.add(site)
        session.commit()
        return site.id


def test_save_rejects_evidence_emptied_after_validation(engine: Engine, site_id: int) -> None:
    emptied = _finding().model_copy(update={"evidencia": {}})
    with Session(engine) as session, pytest.raises(ValueError, match="evidencia"):
        save_findings(session, site_id, [emptied])
    with Session(engine) as session:
        assert session.exec(select(Finding)).all() == []


def test_save_finding_with_action(engine: Engine, site_id: int) -> None:
    data = _finding(
        datos={"valor": float("nan"), "lista": (1, 2)},
        accion=ActionData(urgencia=Urgency.THIS_MONTH, que_hacer="Hacer algo"),
    )
    with Session(engine) as session:
        [saved] = save_findings(session, site_id, [data])
        finding_id = saved.id
    with Session(engine) as session:
        finding = session.get(Finding, finding_id)
        assert finding is not None
        assert finding.datos == {"valor": None, "lista": [1, 2]}
        action = session.exec(select(Action)).one()
        assert action.hallazgo_id == finding_id
        assert action.urgencia == Urgency.THIS_MONTH
        assert action.ahorro_soles_anio is None


def test_save_all_salaverry_findings(engine: Engine, site_id: int, salaverry: SedeContext) -> None:
    with Session(engine) as session:
        saved = save_findings(session, site_id, run_all(salaverry))
        assert len(saved) == 13  # 4 de plata + 5 de fallas + 3 de acciones + 1 técnico
    with Session(engine) as session:
        assert len(session.exec(select(Finding)).all()) == 13
        assert session.exec(select(Finding).where(Finding.id == 13)).one().pantalla == "tecnico"
        # precio_energia, equipo_apagado, noches_anomalas, limite_contrato, cobro_vad,
        # banco_condensadores, equipos_en_paralelo, plano_vs_real y sin_medir
        actions = session.exec(select(Action)).all()
        assert len(actions) == 9
        assert all(action.urgencia is not None for action in actions)


# --- Reglas de borde ------------------------------------------------------------------


def test_price_needs_at_least_four_bills(salaverry: SedeContext) -> None:
    few = SedeContext(
        meters=salaverry.meters,
        consumption=salaverry.consumption,
        monthly_energy=salaverry.monthly_energy,
        bills=salaverry.bills[:3],
        exchange_rate=salaverry.exchange_rate,
    )
    assert PrecioEnergia().run(few) == []


def test_period_text() -> None:
    assert month_name("2026-09") == "septiembre"
    assert period_text(["2026-04", "2026-09"]) == "abril a septiembre de 2026"
    assert period_text(["2025-12", "2026-02"]) == "diciembre de 2025 a febrero de 2026"
