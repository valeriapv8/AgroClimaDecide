"""Pruebas de API para /zones y /lots con BD temporal y owner_ref anonimizado."""

from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base, get_db
from app.main import app
from app.models import Lot


@pytest.fixture()
def temp_client(tmp_path: Path):
    db_file = tmp_path / "test_lots.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as client:
        yield client, TestingSession
    app.dependency_overrides.clear()


def test_list_zones(temp_client):
    client, _ = temp_client
    r = client.get("/zones")
    assert r.status_code == 200
    data = r.json()
    assert data["default_zone"] == "san_julian"
    assert any(z["id"] == "san_julian" for z in data["zones"])


def test_create_read_delete_lot_and_owner_hash(temp_client):
    client, TestingSession = temp_client
    sowing = date(2026, 11, 1)
    payload = {
        "zone_id": "san_julian",
        "lat": -16.9105,
        "lon": -62.6154,
        "hectares": 75.0,
        "sowing_date": sowing.isoformat(),
        "source": "telegram",
        "owner_ref": "tg_user_987654",
    }
    res = client.post("/lots", json=payload)
    assert res.status_code == 201
    created = res.json()
    lot_id = created["id"]
    assert created["cycle_days_assumption"] is True
    assert created["geometry_source"] == "point_buffer"
    assert created["data_origin"] == "real"
    assert created["warnings"] == []

    # Verificar en BD que owner_ref se guardó como hash distinto del original
    with TestingSession() as db:
        row = db.get(Lot, lot_id)
        assert row is not None
        assert row.owner_ref != "tg_user_987654"
        assert len(row.owner_ref) == 64

    # Leer con etapa y riesgo a as_of=2026-11-24
    get_res = client.get(f"/lots/{lot_id}?as_of=2026-11-24")
    assert get_res.status_code == 200
    lot_data = get_res.json()
    assert lot_data["stage"]["stage_id"] == "V"
    assert lot_data["risk"]["level"] in ("green", "yellow", "red")

    # Borrar
    del_res = client.delete(f"/lots/{lot_id}")
    assert del_res.status_code == 200
    assert client.get(f"/lots/{lot_id}").status_code == 404


def test_lots_validations_and_radius_warning(temp_client):
    client, _ = temp_client
    today = date.today()

    # Hectáreas inválidas
    bad_ha = {
        "zone_id": "san_julian",
        "lat": -16.91,
        "lon": -62.61,
        "hectares": 6000.0,
        "sowing_date": today.isoformat(),
        "source": "web",
        "owner_ref": "u1",
    }
    assert client.post("/lots", json=bad_ha).status_code == 422

    # Siembra > hoy + 30 días
    bad_sow = dict(bad_ha, hectares=50.0, sowing_date=(today + timedelta(days=45)).isoformat())
    assert client.post("/lots", json=bad_sow).status_code == 422

    # Fuera del bbox -> 422
    out_bbox = dict(bad_ha, hectares=50.0, lat=-18.0, lon=-63.5)
    assert client.post("/lots", json=out_bbox).status_code == 422

    # Dentro del bbox pero fuera de 15 km -> 201 con warning outside_climate_radius
    far_in_bbox = dict(bad_ha, hectares=50.0, lat=-16.55, lon=-63.10)
    r_warn = client.post("/lots", json=far_in_bbox)
    assert r_warn.status_code == 201
    assert "outside_climate_radius" in r_warn.json()["warnings"]
