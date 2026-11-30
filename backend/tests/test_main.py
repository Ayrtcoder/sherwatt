"""Pruebas del esqueleto de la API: health, errores y CORS (B1)."""

from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.config import Settings
from app.main import create_app


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"estado": "ok"}


def test_routes_live_under_api_prefix(client: TestClient) -> None:
    assert client.get("/health").status_code == 404


def test_unknown_route_returns_simple_error(client: TestClient) -> None:
    response = client.get("/api/v1/no-existe")
    assert response.status_code == 404
    assert response.json() == {"error": "No encontramos lo que buscas."}


def test_wrong_method_returns_simple_error(client: TestClient) -> None:
    response = client.post("/api/v1/health")
    assert response.status_code == 405
    assert response.json() == {"error": "Esta acción no está permitida aquí."}


def _app_with_test_routes(settings: Settings) -> TestClient:
    app = create_app(settings)

    @app.get("/api/v1/prueba/propio")
    def own_message() -> None:
        raise HTTPException(status_code=404, detail="No encontramos esa sede.")

    class Body(BaseModel):
        nombre: str

    @app.post("/api/v1/prueba/validacion")
    def validation(body: Body) -> dict[str, str]:
        return {"nombre": body.nombre}

    @app.get("/api/v1/prueba/falla")
    def crash() -> None:
        raise RuntimeError("detalle interno que el usuario no debe ver")

    return TestClient(app, raise_server_exceptions=False)


def test_own_error_message_is_kept(settings: Settings) -> None:
    response = _app_with_test_routes(settings).get("/api/v1/prueba/propio")
    assert response.status_code == 404
    assert response.json() == {"error": "No encontramos esa sede."}


def test_validation_error_uses_contract_format(settings: Settings) -> None:
    response = _app_with_test_routes(settings).post("/api/v1/prueba/validacion", json={})
    assert response.status_code == 422
    assert response.json() == {"error": "Faltan datos o alguno no tiene el formato correcto."}


def test_unexpected_error_hides_trace(settings: Settings) -> None:
    response = _app_with_test_routes(settings).get("/api/v1/prueba/falla")
    assert response.status_code == 500
    body = response.json()
    assert set(body) == {"error"}
    assert "detalle interno" not in response.text
    assert "Traceback" not in response.text


def test_cors_allows_configured_frontend(client: TestClient) -> None:
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_rejects_unknown_origin(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"Origin": "http://otro-sitio.com"})
    assert "access-control-allow-origin" not in response.headers
