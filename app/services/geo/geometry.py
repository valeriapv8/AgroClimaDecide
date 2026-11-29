"""Utilidades geoespaciales en WGS84 y proyección métrica UTM."""

import math

from pyproj import Transformer
from shapely.geometry import Polygon, mapping, shape
from shapely.ops import transform


def utm_epsg_for_lon_lat(lat: float, lon: float) -> int:
    """Devuelve el código EPSG UTM correspondiente (p. ej. 32720 para San Julián, 20S)."""
    zone = int((lon + 180.0) // 6.0) + 1
    return (32700 + zone) if lat < 0 else (32600 + zone)


def distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distancia Haversine en kilómetros entre dos puntos (lat, lon)."""
    r_km = 6371.0
    lat1, lon1 = a
    lat2, lon2 = b
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    h = (
        math.sin(dlat / 2.0) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2.0) ** 2
    )
    return 2.0 * r_km * math.atan2(math.sqrt(h), math.sqrt(1.0 - h))


def point_to_square(lat: float, lon: float, hectares: float) -> dict:
    """Genera un polígono cuadrado GeoJSON (WGS84) cuya área métrica UTM = hectares."""
    if hectares <= 0:
        raise ValueError(f"Las hectáreas deben ser > 0 (recibido: {hectares}).")

    epsg = utm_epsg_for_lon_lat(lat, lon)
    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)
    to_wgs = Transformer.from_crs(f"EPSG:{epsg}", "EPSG:4326", always_xy=True)

    cx, cy = to_utm.transform(lon, lat)
    half_side_m = math.sqrt(hectares * 10_000.0) / 2.0
    utm_poly = Polygon(
        [
            (cx - half_side_m, cy - half_side_m),
            (cx + half_side_m, cy - half_side_m),
            (cx + half_side_m, cy + half_side_m),
            (cx - half_side_m, cy + half_side_m),
            (cx - half_side_m, cy - half_side_m),
        ]
    )
    wgs_poly = transform(to_wgs.transform, utm_poly)
    return mapping(wgs_poly)


def polygon_area_ha(geom_geojson: dict) -> float:
    """Calcula el área real en hectáreas de un polígono GeoJSON (WGS84) en UTM."""
    geom = shape(geom_geojson)
    if geom.is_empty or not geom.is_valid:
        raise ValueError("La geometría GeoJSON es inválida o está vacía.")
    centroid = geom.centroid
    epsg = utm_epsg_for_lon_lat(centroid.y, centroid.x)
    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)
    utm_geom = transform(to_utm.transform, geom)
    return float(utm_geom.area / 10_000.0)


def validate_in_bbox(geom_geojson: dict, zone_cfg: dict) -> list[str]:
    """Valida que la geometría esté dentro del bbox de la zona y advierte si supera lot_radius_km."""
    geom = shape(geom_geojson)
    if geom.is_empty or not geom.is_valid:
        raise ValueError("La geometría del lote es inválida.")

    min_lon, min_lat, max_lon, max_lat = [float(x) for x in zone_cfg["bbox"]]
    g_min_lon, g_min_lat, g_max_lon, g_max_lat = geom.bounds

    if g_min_lon < min_lon or g_max_lon > max_lon or g_min_lat < min_lat or g_max_lat > max_lat:
        raise ValueError(
            f"La ubicación/geometría queda fuera del bounding box permitido para la zona "
            f"'{zone_cfg['id']}' ({min_lon}, {min_lat}, {max_lon}, {max_lat})."
        )

    warnings: list[str] = []
    radius_km = float(zone_cfg.get("lot_radius_km", 15.0))
    center = zone_cfg["center"]
    c_lat, c_lon = geom.centroid.y, geom.centroid.x
    dist = distance_km((c_lat, c_lon), (float(center["lat"]), float(center["lon"])))
    if dist > radius_km:
        warnings.append("outside_climate_radius")

    return warnings
