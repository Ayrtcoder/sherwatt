"""El plano procesado: armar, guardar y leer plano.json y areas.json (D§2)."""

import json
from pathlib import Path
from typing import Any

from app.services.areas import AREAS_FILE, AreaName
from app.services.plan.linking import MeterRef, link_meters
from app.services.plan.models import PlanData, PlanReadout
from app.services.plan.rules import compute_elements, merge_equal_steps

PLAN_FILE = "plano.json"


def build_plan(readout: PlanReadout, meters: list[MeterRef]) -> PlanData:
    """Valida la lectura, calcula los valores y une los medidores (D§2.1).

    Lanza PlanReadoutError si la lectura no es coherente.
    """
    readout = merge_equal_steps(readout)
    elements = compute_elements(readout)
    linking = link_meters(readout, meters)
    for position, meter in linking.meter_by_element.items():
        elements[position] = elements[position].model_copy(update={"medidor": meter})
    return PlanData(
        lectura=readout, elementos=elements, medidores_sin_unir=linking.unmatched_meters
    )


def plan_areas(plan: PlanData, general_meters: set[str]) -> list[AreaName]:
    """Filas de areas.json: medidores generales unidos a un elemento con área."""
    return [
        AreaName(medidor=e.medidor, tablero=e.codigo, area=e.area)
        for e in plan.elementos
        if e.medidor in general_meters and e.area
    ]


def _write(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return path


def save_plan(plan: PlanData, target_dir: Path) -> Path:
    return _write(target_dir / PLAN_FILE, plan.model_dump(mode="json"))


def load_plan(source_dir: Path) -> PlanData | None:
    """Lee plano.json; None si la sede no tiene plano."""
    path = source_dir / PLAN_FILE
    if not path.exists():
        return None
    return PlanData.model_validate_json(path.read_bytes())


def save_areas(areas: list[AreaName], target_dir: Path) -> Path:
    return _write(target_dir / AREAS_FILE, [a.model_dump(mode="json") for a in areas])
