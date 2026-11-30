"""Recibos ya leídos en data/procesado/<sede>/recibos.json (D§2)."""

import json
from pathlib import Path

from pydantic import TypeAdapter

from app.services.billing.models import BillData

BILLS_FILE = "recibos.json"

_BILLS = TypeAdapter(list[BillData])


def save_bills(bills: list[BillData], target_dir: Path) -> Path:
    """Guarda los recibos ordenados por mes (saltos de línea "\\n", sin fecha)."""
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / BILLS_FILE
    data = [bill.model_dump(mode="json") for bill in sorted(bills, key=lambda b: b.mes)]
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return path


def load_bills(source_dir: Path) -> list[BillData]:
    """Lee y valida los recibos de una sede."""
    path = source_dir / BILLS_FILE
    if not path.exists():
        raise FileNotFoundError(f"No están los recibos procesados en {path}")
    return _BILLS.validate_json(path.read_bytes())
