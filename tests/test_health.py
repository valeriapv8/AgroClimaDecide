"""Pruebas unitarias para el esqueleto y /health."""

from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint():
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["app"] == "agroclima-decide"
    assert data["default_zone"] == "san_julian"
    assert data["database_ok"] is True
