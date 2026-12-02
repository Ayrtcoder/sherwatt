"""B15: huellas de los archivos y búsqueda en la caché."""

import io
import zipfile
from pathlib import Path

import pytest

from app.config import BACKEND_DIR, Settings
from app.services.fingerprints import (
    CachedSite,
    Fingerprints,
    consumption_fingerprint,
    find_plan,
    load_fingerprints,
)
from app.services.ingestion.errors import IngestionError
from app.services.ingestion.processed import file_sha256
from app.services.ingestion.reader import MSG_ZIP_WITHOUT_CSV
from scripts import registrar_huellas

DATA_DIR = BACKEND_DIR.parent / "data"
CSV = b"Fecha,Hora\n2026-04-01,00:00\n"


def _zip(path: Path, members: dict[str, bytes]) -> Path:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    path.write_bytes(buffer.getvalue())
    return path


def test_csv_and_its_zip_have_the_same_fingerprint(tmp_path: Path) -> None:
    """Así un ZIP del mismo CSV que ya se procesó sale de la caché."""
    csv = tmp_path / "consumo.csv"
    csv.write_bytes(CSV)
    packed = _zip(tmp_path / "consumo.zip", {"carpeta/consumo.csv": CSV, "__MACOSX/x.csv": b"x"})
    assert consumption_fingerprint(packed) == consumption_fingerprint(csv) == file_sha256(csv)


def test_zip_without_csv(tmp_path: Path) -> None:
    packed = _zip(tmp_path / "consumo.zip", {"leeme.txt": b"hola"})
    with pytest.raises(IngestionError, match=MSG_ZIP_WITHOUT_CSV):
        consumption_fingerprint(packed)


def test_plan_matches_the_same_set_in_any_order(tmp_path: Path) -> None:
    (tmp_path / "plano.json").write_text("{}", encoding="utf-8")
    site = CachedSite(tmp_path, Fingerprints(plano=["a", "b"]))
    assert find_plan([site], ["b", "a"]) == tmp_path
    assert find_plan([site], ["a"]) is None
    assert find_plan([site], ["a", "b", "c"]) is None


def test_demo_fingerprints_match_the_raw_files(tmp_path: Path) -> None:
    """huellas.json de la demo es lo que calcula registrar_huellas con data/crudo/
    (se salta si los datos crudos no están en esta computadora)."""
    if not (DATA_DIR / "crudo" / "lector_recibos").exists():
        pytest.skip("Sin data/crudo/")
    folders = [p.parent for p in (DATA_DIR / "procesado").glob("*/huellas.json")]
    assert folders, "La sede de demo debe tener huellas.json"
    for folder in folders:
        committed = load_fingerprints(folder)
        copy = tmp_path / "data" / "procesado" / folder.name
        copy.mkdir(parents=True)
        for name in ("ingesta.json", "plano.json", "recibos.json"):
            (copy / name).write_bytes((folder / name).read_bytes())
        (tmp_path / "data" / "crudo").mkdir(exist_ok=True)
        settings = Settings(_env_file=None, data_dir=tmp_path / "data")
        raw = DATA_DIR / "crudo"
        args = [
            "--sede",
            folder.name,
            "--plano",
            str(raw / "plano"),
            "--recibos",
            str(raw / "recibos"),
        ]
        consumption = registrar_huellas.find_consumption(
            sorted([*raw.glob("*.csv"), *raw.glob("*.zip")]), committed.consumo or ""
        )
        calls = raw / "lector_recibos" / folder.name / "llamadas.json"
        (tmp_path / "data" / "crudo" / "lector_recibos" / folder.name).mkdir(parents=True)
        (
            tmp_path / "data" / "crudo" / "lector_recibos" / folder.name / "llamadas.json"
        ).write_bytes(calls.read_bytes())
        assert registrar_huellas.main([*args, "--consumo", str(consumption)], settings) == 0
        assert load_fingerprints(copy) == committed
