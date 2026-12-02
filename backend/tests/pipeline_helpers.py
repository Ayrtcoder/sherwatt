"""Ayudas para probar "agregar sede" (B15) sin IA y sin los datos crudos.

Se copia data/procesado/salaverry/ a una carpeta temporal y se suben archivos
sintéticos pequeños. Con huellas.json se decide qué etapas salen de la caché.
"""

import hashlib
import io
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image
from sqlalchemy.engine import Engine
from sqlmodel import Session

from app.config import BACKEND_DIR, Settings
from app.db import build_engine, create_tables
from app.services.billing.processed import load_bills
from app.services.fingerprints import FINGERPRINTS_FILE, Fingerprints, save_fingerprints
from app.services.site_upload import create_site
from tests.agents.fakes import drawing_pdf

DEMO = BACKEND_DIR.parent / "data" / "procesado" / "salaverry"
DEMO_NAME = "salaverry"
CSV_HEADER = (
    "Fecha,Hora,Tablero,Punto de Medicion,Potencia activa total,Potencia reactiva total,"
    "Consumo de energía activa hacia adelante,Consumo de energía reactiva hacia adelante\n"
)


@dataclass
class Upload:
    """Imita un UploadFile: nombre y contenido."""

    filename: str | None
    data: bytes
    file: io.BytesIO = field(init=False)

    def __post_init__(self) -> None:
        self.file = io.BytesIO(self.data)


@dataclass
class UploadSet:
    consumo: Upload
    plano: list[Upload]
    recibos: list[Upload]


def uploads() -> UploadSet:
    """Archivos sintéticos: un CSV de una fila, un plano en PDF y otro en PNG, y un
    PDF distinto por cada recibo de la demo."""
    months = len(load_bills(DEMO))
    image = io.BytesIO()
    Image.new("L", (300, 200), 0).save(image, format="PNG")
    return UploadSet(
        consumo=Upload(
            "consumo zeia.csv", (CSV_HEADER + "2026-04-01,00:00,T,M,1,0,0,0\n").encode()
        ),
        plano=[
            Upload("lamina 1.pdf", drawing_pdf([(400, 300, True)])),
            Upload("lamina 2.png", image.getvalue()),
        ],
        recibos=[
            Upload(f"recibo {i}.pdf", drawing_pdf([(300 + 10 * i, 200, True)]))
            for i in range(months)
        ],
    )


def sha(upload: Upload) -> str:
    return hashlib.sha256(upload.data).hexdigest()


def demo_data_dir(tmp_path: Path, with_texts: bool = True) -> Path:
    """DATA_DIR temporal con una copia de la sede de demo (sin huellas.json)."""
    data_dir = tmp_path / "data"
    target = data_dir / "procesado" / DEMO_NAME
    shutil.copytree(DEMO, target, ignore=shutil.ignore_patterns(FINGERPRINTS_FILE))
    if not with_texts:
        (target / "textos.json").unlink()
    return data_dir


def register(
    data_dir: Path,
    files: UploadSet,
    consumo: bool = True,
    plano: bool = True,
    recibos: bool = True,
) -> None:
    """huellas.json de la demo apuntando a los archivos sintéticos."""
    months = [bill.mes for bill in sorted(load_bills(DEMO), key=lambda b: b.mes)]
    fingerprints = Fingerprints(
        consumo=sha(files.consumo) if consumo else None,
        plano=sorted(sha(u) for u in files.plano) if plano else [],
        recibos={sha(u): m for u, m in zip(files.recibos, months, strict=True)} if recibos else {},
    )
    save_fingerprints(fingerprints, data_dir / "procesado" / DEMO_NAME)


def make_settings(tmp_path: Path, data_dir: Path) -> Settings:
    return Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'b15.db').as_posix()}",
        data_dir=data_dir,
    )


def make_engine(settings: Settings) -> Engine:
    engine = build_engine(settings.database_url)
    create_tables(engine)
    return engine


def upload_site(engine: Engine, settings: Settings, files: UploadSet, nombre: str = "Nueva") -> int:
    """Crea la sede como POST /sedes (sin procesarla) y devuelve su id."""
    with Session(engine) as session:
        created = create_site(
            session, settings, nombre, [files.consumo], list(files.plano), list(files.recibos)
        )
    return created.id


def without_ids(value: Any) -> Any:
    """La respuesta sin ids de la base (cambian de una sede a otra)."""
    if isinstance(value, dict):
        return {
            k: without_ids(v)
            for k, v in value.items()
            if k not in {"id", "hallazgo_id", "evidencia_url"}
        }
    if isinstance(value, list):
        return [without_ids(v) for v in value]
    return value
