"""B15: POST /sedes (D§8) y CA2.1 con la caché, sin IA."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func
from sqlmodel import Session, select

from app.api.sedes import pipeline_clients
from app.config import Settings
from app.models import Site
from app.services import pipeline
from app.services.agents.llm import LLMClient
from app.services.demo_loader import load_site
from app.services.site_folder import raw_folder
from tests.pipeline_helpers import (
    DEMO_NAME,
    Upload,
    UploadSet,
    demo_data_dir,
    make_engine,
    make_settings,
    register,
    uploads,
    without_ids,
)
from tests.test_api_sedes import make_client

API = "/api/v1"


def _no_ai() -> LLMClient:
    raise AssertionError("Con caché no se debe crear ningún cliente de IA.")


def _api(tmp_path: Path, with_demo: bool) -> Iterator[tuple[TestClient, Settings, Any]]:
    data_dir = demo_data_dir(tmp_path)
    settings = make_settings(tmp_path, data_dir)
    engine = make_engine(settings)
    if with_demo:
        with Session(engine) as session:
            load_site(session, data_dir, DEMO_NAME, settings.tipo_cambio)
    client = make_client(engine, settings)
    overrides = client.app.dependency_overrides  # type: ignore[attr-defined]
    overrides[pipeline_clients] = lambda: pipeline.Clients(_no_ai, _no_ai, _no_ai)
    yield client, settings, engine
    engine.dispose()


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[tuple[TestClient, Settings, Any]]:
    """API con la demo cargada (sede 1) y huellas que apuntan a los archivos sintéticos."""
    yield from _api(tmp_path, with_demo=True)


@pytest.fixture
def empty(tmp_path: Path) -> Iterator[tuple[TestClient, Settings, Any]]:
    """API con la base vacía (la demo solo como caché en disco)."""
    yield from _api(tmp_path, with_demo=False)


def form(files: UploadSet, nombre: str | None = "Sede nueva") -> dict[str, Any]:
    parts: list[tuple[str, tuple[str, bytes]]] = [
        ("consumo", (files.consumo.filename or "", files.consumo.data))
    ]
    parts += [("plano", (u.filename or "", u.data)) for u in files.plano]
    parts += [("recibos", (u.filename or "", u.data)) for u in files.recibos]
    data = {} if nombre is None else {"nombre": nombre}
    return {"data": data, "files": parts}


def site_count(engine: Any) -> int:
    with Session(engine) as session:
        return session.exec(select(func.count()).select_from(Site)).one()


def test_same_files_as_demo_give_the_same_results(setup: tuple[TestClient, Settings, Any]) -> None:
    """CA2.1: subir los archivos de la sede de demo crea una sede nueva con los
    mismos resultados, toda desde la caché (sin IA)."""
    api, settings, _ = setup
    files = uploads()
    register(settings.data_dir, files)
    response = api.post(f"{API}/sedes", **form(files))
    assert response.status_code == 202
    assert response.json() == {"id": 2, "estado": "procesando", "etapa": "consumo"}

    # TestClient corre la tarea en segundo plano antes de devolver la respuesta.
    detail = api.get(f"{API}/sedes/2").json()
    assert detail["estado"] == "lista", detail["error"]
    assert detail["etapa"] == "listo"
    assert detail["periodo"] == api.get(f"{API}/sedes/1").json()["periodo"]
    for page in ("plata", "fallas", "acciones", "plano"):
        new = api.get(f"{API}/sedes/2/{page}").json()
        demo = api.get(f"{API}/sedes/1/{page}").json()
        assert without_ids(new) == without_ids(demo), page
    sites = {s["id"]: s for s in api.get(f"{API}/sedes").json()}
    assert without_ids(sites[2]) | {"nombre": "x"} == without_ids(sites[1]) | {"nombre": "x"}
    # Los originales quedan en crudo/ (no van al repositorio).
    with Session(setup[2]) as session:
        site = session.get(Site, 2)
        assert site is not None and site.carpeta and site.carpeta.startswith("subidas/")
        raw = raw_folder(settings.data_dir, site.carpeta)
    assert sorted(p.name for p in (raw / "plano").iterdir()) == [
        "01_lamina 1.pdf",
        "02_lamina 2.png",
    ]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda f: (f, None), "Escribe el nombre de la sede."),
        (lambda f: (f, "   "), "Escribe el nombre de la sede."),
        (
            lambda f: (UploadSet(f.consumo, f.plano, []), "Sede"),
            "Falta el archivo de recibos.",
        ),
        (
            lambda f: (UploadSet(f.consumo, [], f.recibos), "Sede"),
            "Falta el archivo de plano.",
        ),
        (
            lambda f: (UploadSet(Upload("datos.xlsx", b"PK\x03\x04x"), f.plano, f.recibos), "Sede"),
            "datos.xlsx: el consumo debe ser el CSV que exporta Zeia o un ZIP con ese CSV.",
        ),
        (
            lambda f: (UploadSet(Upload("consumo.zip", b"no zip"), f.plano, f.recibos), "Sede"),
            "consumo.zip: el consumo debe ser el CSV que exporta Zeia o un ZIP con ese CSV.",
        ),
        (
            lambda f: (UploadSet(f.consumo, [Upload("plano.dwg", b"AC1027")], f.recibos), "Sede"),
            "plano.dwg: el plano debe venir en PDF o en imagen PNG o JPG.",
        ),
        (
            lambda f: (
                UploadSet(f.consumo, f.plano, [Upload("abril.pdf", f.plano[1].data)]),
                "Sede",
            ),
            "abril.pdf: cada recibo debe ser un PDF.",
        ),
    ],
)
def test_bad_request_says_what_is_wrong(
    empty: tuple[TestClient, Settings, Any], change: Any, message: str
) -> None:
    api, settings, engine = empty
    files, nombre = change(uploads())
    response = api.post(f"{API}/sedes", **form(files, nombre))
    assert response.status_code == 400
    assert response.json() == {"error": message}
    assert site_count(engine) == 0  # no se creó nada
    assert not (settings.data_dir / "crudo").exists()


def test_failed_processing_is_visible_in_detail(empty: tuple[TestClient, Settings, Any]) -> None:
    """Un archivo que no se puede leer: la sede queda en error con un mensaje simple
    y las pantallas responden 409."""
    api, _, _ = empty
    files = uploads()
    files.consumo = Upload("consumo.csv", b"columna\n1\n")
    response = api.post(f"{API}/sedes", **form(files))
    assert response.status_code == 202
    assert response.json() == {"id": 1, "estado": "procesando", "etapa": "consumo"}
    detail = api.get(f"{API}/sedes/1").json()
    assert detail["estado"] == "error"
    assert detail["etapa"] == "consumo"
    assert detail["error"].startswith("Consumo: Al archivo de consumo le faltan estas columnas")
    assert api.get(f"{API}/sedes/1/plata").status_code == 409
