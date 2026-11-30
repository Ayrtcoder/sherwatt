"""Ingesta y limpieza del consumo exportado por Zeia (D§4)."""

from app.services.ingestion.errors import IngestionError
from app.services.ingestion.ingest import IngestionResult, MeterInfo, ingest

__all__ = ["IngestionError", "IngestionResult", "MeterInfo", "ingest"]
