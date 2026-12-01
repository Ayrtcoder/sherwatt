"""Contexto de Salaverry para los detectores: solo data/procesado/ (sin CSV crudo)."""

import pytest

from app.config import BACKEND_DIR
from app.services.billing.processed import load_bills
from app.services.detectors import SedeContext
from app.services.ingestion.processed import load_processed
from app.services.plan.processed import load_plan

PROCESSED_DIR = BACKEND_DIR.parent / "data" / "procesado" / "salaverry"
TC = 3.45


@pytest.fixture(scope="session")
def salaverry() -> SedeContext:
    return SedeContext.from_processed(
        load_processed(PROCESSED_DIR),
        load_bills(PROCESSED_DIR),
        exchange_rate=TC,
        plan=load_plan(PROCESSED_DIR),
    )
