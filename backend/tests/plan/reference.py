"""Datos de Salaverry para las pruebas del plano: la lectura manual (F3) y sus medidores."""

import json
from pathlib import Path

from app.config import BACKEND_DIR
from app.services.plan.linking import MeterRef
from app.services.plan.models import PlanData, PlanReadout
from app.services.plan.processed import build_plan

FIXTURES = BACKEND_DIR / "tests" / "fixtures"
REFERENCE_FILE = FIXTURES / "plano_referencia.json"
PROCESSED_DIR = BACKEND_DIR.parent / "data" / "procesado" / "salaverry"
EXAMPLES_DIR = BACKEND_DIR.parent / "specs" / "ejemplos_api"


def reference_readout() -> PlanReadout:
    return PlanReadout.model_validate_json(REFERENCE_FILE.read_bytes())


def raw_meters(processed_dir: Path = PROCESSED_DIR) -> list[dict]:
    return json.loads((processed_dir / "medidores.json").read_text(encoding="utf-8"))


def salaverry_meters() -> list[MeterRef]:
    return [MeterRef(m["nombre"], m["duplicado_de"]) for m in raw_meters()]


def salaverry_generals() -> set[str]:
    return {m["nombre"] for m in raw_meters() if m["es_general"] and not m["duplicado_de"]}


def reference_plan() -> PlanData:
    return build_plan(reference_readout(), salaverry_meters())
