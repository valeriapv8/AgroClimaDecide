"""Pruebas de API para /map/* (config i18n, boundary, extent, lots.geojson)."""

import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base, get_db
from app.main import app
from app.models import Lot
from app.services.geo.geometry import point_to_square


@pytest.fixture()
def map_client(tmp_path: Path):
    db_file = tmp_path / "test_map.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    with TestingSession() as db:
        poly = point_to_square(-16.9105, -62.6154, 80.0)
        db.add(
            Lot(
                zone_id="san_julian",
                owner_ref="hash_demo",
                hectares=80.0,
                sowing_date=date(2026, 11, 10),
                cycle_days=115,
                cycle_days_assumption=True,
                geometry_geojson=json.dumps(poly),
                geometry_source="simulated",
                data_origin="simulated",
            )
        )
        db.commit()

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_map_config_i18n_and_required_basemaps(map_client):
    r_es = map_client.get("/map/config?zone=san_julian&lang=es")
    r_en = map_client.get("/map/config?zone=san_julian&lang=en")
    assert r_es.status_code == 200
    assert r_en.status_code == 200

    d_es = r_es.json()
    d_en = r_en.json()
    assert {b["id"] for b in d_es["basemaps"]} >= {"streets", "satellite"}
    assert d_es["legend"]["title"] != d_en["legend"]["title"]
    assert d_es["basemaps"][0]["label"] != d_en["basemaps"][0]["label"]


def test_boundary_extent_and_lots_geojson(map_client):
    rb = map_client.get("/map/zones/san_julian/boundary.geojson")
    assert rb.status_code == 200
    assert rb.json()["type"] == "Feature"
    assert rb.json()["geometry"]["type"] == "Polygon"

    re = map_client.get("/map/zones/san_julian/extent")
    assert re.status_code == 200
    assert len(re.json()["bbox"]) == 4

    rl = map_client.get("/map/zones/san_julian/lots.geojson?as_of=2026-11-24")
    assert rl.status_code == 200
    fc = rl.json()
    assert fc["type"] == "FeatureCollection"
    assert len(fc["features"]) == 1
    props = fc["features"][0]["properties"]
    for key in ("risk_level", "stage", "hectares", "sowing_date", "data_origin", "geometry_source"):
        assert key in props
    assert props["risk_level"] in ("green", "yellow", "red")
