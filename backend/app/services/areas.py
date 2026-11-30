"""Nombre para mostrar y código de tablero de cada área (D§8 "Nombres de áreas").

Único lugar del código que traduce el nombre de un medidor general al área que
ve el gerente. El dato vive en data/procesado/<sede>/areas.json (D§2), nunca
escrito aquí. Se aplica al armar la respuesta de la API; los detectores siguen
usando el nombre del medidor.
"""

from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from app.services.detectors.reparto_por_area import UNMEASURED

AREAS_FILE = "areas.json"


class AreaName(BaseModel):
    """Un medidor general con su código de tablero y su nombre para mostrar."""

    medidor: str | None
    tablero: str | None
    area: str


_AREAS = TypeAdapter(list[AreaName])


def load_areas(source_dir: Path) -> dict[str, AreaName]:
    """Lee areas.json de la sede; sin archivo, no hay mapeo (cada área usa su medidor)."""
    path = source_dir / AREAS_FILE
    if not path.exists():
        return {}
    items = _AREAS.validate_json(path.read_bytes())
    return {item.medidor: item for item in items if item.medidor is not None}


def area_for(medidor: str, areas: dict[str, AreaName]) -> AreaName:
    """Área de un medidor general (o de "Sin medir").

    Sin mapeo: el nombre para mostrar es el del medidor y el código queda vacío.
    """
    if medidor == UNMEASURED:
        return AreaName(medidor=None, tablero=None, area=UNMEASURED)
    if medidor in areas:
        return areas[medidor]
    return AreaName(medidor=medidor, tablero=None, area=medidor)
