"""Pruebas unitarias para geometría UTM, validación en bbox/radio y generador simulado."""

import pytest
from shapely.geometry import shape
from shapely.strtree import STRtree

from app.seed.generate_lots import generate_lots
from app.services.geo.geometry import (
    distance_km,
    point_to_square,
    polygon_area_ha,
    utm_epsg_for_lon_lat,
    validate_in_bbox,
)
from app.settings import load_zones_config


def test_point_to_square_area_within_one_percent():
    zone = load_zones_config()["zones"]["san_julian"]
    lat = float(zone["center"]["lat"])
    lon = float(zone["center"]["lon"])

    assert utm_epsg_for_lon_lat(lat, lon) == 32720  # UTM 20S

    for target_ha in (25.0, 100.0, 350.0):
        poly = point_to_square(lat, lon, target_ha)
        actual_ha = polygon_area_ha(poly)
        assert abs(actual_ha - target_ha) / target_ha < 0.01


def test_validate_bbox_error_and_radius_warning():
    zone = load_zones_config()["zones"]["san_julian"]

    # Punto fuera del bbox de San Julián
    outside_poly = point_to_square(-17.8, -63.2, 50.0)
    with pytest.raises(ValueError) as exc:
        validate_in_bbox(outside_poly, zone)
    assert "bounding box" in str(exc.value).lower()

    # Punto dentro del bbox pero a > 15 km del centro urbano
    far_poly = point_to_square(-16.55, -63.10, 50.0)
    warnings = validate_in_bbox(far_poly, zone)
    assert "outside_climate_radius" in warnings


def test_generate_lots_deterministic_no_overlaps_within_radius():
    zone = load_zones_config()["zones"]["san_julian"]
    c_lat = float(zone["center"]["lat"])
    c_lon = float(zone["center"]["lon"])
    radius_km = float(zone["lot_radius_km"])

    lots1 = generate_lots(2023, n=200, zone_id="san_julian")
    lots2 = generate_lots(2023, n=200, zone_id="san_julian")

    assert len(lots1) == 200
    assert lots1 == lots2  # determinismo

    geoms = [shape(l["geometry_geojson"]) for l in lots1]
    tree = STRtree(geoms)

    for idx, (lot, geom) in enumerate(zip(lots1, geoms)):
        area_ha = polygon_area_ha(lot["geometry_geojson"])
        assert abs(area_ha - lot["hectares"]) / lot["hectares"] < 0.01
        assert distance_km((geom.centroid.y, geom.centroid.x), (c_lat, c_lon)) <= radius_km
        hits = [j for j in tree.query(geom) if j != idx and geom.intersects(geoms[j])]
        assert hits == []
