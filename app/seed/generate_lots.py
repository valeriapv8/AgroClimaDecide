"""Generador determinista de ~200 lotes simulados con polígonos sin superposición."""

import math
from datetime import date, timedelta

import numpy as np
import yaml
from pyproj import Transformer
from shapely.geometry import Polygon, mapping
from shapely.ops import transform
from shapely.strtree import STRtree

from app.services.geo.geometry import distance_km, utm_epsg_for_lon_lat
from app.settings import CONFIG_DIR, load_zones_config


def generate_lots(
    campaign_start_year: int,
    n: int = 200,
    zone_id: str = "san_julian",
) -> list[dict]:
    """Genera `n` lotes simulados deterministas dentro de `lot_radius_km` sin solapes."""
    zones_cfg = load_zones_config()
    if zone_id not in zones_cfg.get("zones", {}):
        raise ValueError(f"Zona desconocida: '{zone_id}'.")
    zone = zones_cfg["zones"][zone_id]

    with (CONFIG_DIR / "seed.yaml").open("r", encoding="utf-8") as fh:
        seed_cfg = yaml.safe_load(fh)

    rng = np.random.default_rng(int(seed_cfg["random_seed"]))
    c_lat = float(zone["center"]["lat"])
    c_lon = float(zone["center"]["lon"])
    radius_km = float(zone.get("lot_radius_km", 15.0))

    epsg = utm_epsg_for_lon_lat(c_lat, c_lon)
    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)
    to_wgs = Transformer.from_crs(f"EPSG:{epsg}", "EPSG:4326", always_xy=True)
    cx, cy = to_utm.transform(c_lon, c_lat)

    sw = seed_cfg["sowing_window"]
    sow_start = date(campaign_start_year, int(sw["start_month"]), int(sw["start_day"]))
    sow_end = date(campaign_start_year, int(sw["end_month"]), int(sw["end_day"]))
    sow_peak = date(campaign_start_year, int(sw["peak_month"]), int(sw["peak_day"]))
    std_days = float(sw["std_days"])
    peak_offset = (sow_peak - sow_start).days
    max_offset = (sow_end - sow_start).days

    hc = seed_cfg["hectares"]
    min_ha = float(hc["min_ha"])
    max_ha = float(hc["max_ha"])
    ln_mean = float(hc["lognormal_mean"])
    ln_sigma = float(hc["lognormal_sigma"])

    cyc_variants = [int(v["days"]) for v in seed_cfg["cycle_variants"]]
    cyc_weights = [float(v["weight"]) for v in seed_cfg["cycle_variants"]]
    cyc_probs = np.array(cyc_weights) / np.sum(cyc_weights)

    placed_utm: list[Polygon] = []
    tree: STRtree | None = None
    lots: list[dict] = []

    max_attempts = n * 40
    attempts = 0
    # Margen de 1.5 km para que el polígono completo quede dentro del radio
    max_center_r_m = max(1000.0, (radius_km - 1.5) * 1000.0)

    while len(lots) < n and attempts < max_attempts:
        attempts += 1
        ha = float(np.clip(rng.lognormal(ln_mean, ln_sigma), min_ha, max_ha))
        ha = round(ha, 2)
        area_m2 = ha * 10_000.0
        aspect = float(rng.uniform(0.75, 1.35))
        width = math.sqrt(area_m2 * aspect)
        height = area_m2 / width

        r_m = max_center_r_m * math.sqrt(float(rng.uniform(0.0, 1.0)))
        theta = float(rng.uniform(0.0, 2.0 * math.pi))
        px = cx + r_m * math.cos(theta)
        py = cy + r_m * math.sin(theta)

        poly_utm = Polygon(
            [
                (px - width / 2.0, py - height / 2.0),
                (px + width / 2.0, py - height / 2.0),
                (px + width / 2.0, py + height / 2.0),
                (px - width / 2.0, py + height / 2.0),
                (px - width / 2.0, py - height / 2.0),
            ]
        )

        if tree is not None:
            candidates = tree.query(poly_utm)
            if any(poly_utm.intersects(placed_utm[idx]) for idx in candidates):
                continue

        poly_wgs = transform(to_wgs.transform, poly_utm)
        cent = poly_wgs.centroid
        if distance_km((cent.y, cent.x), (c_lat, c_lon)) > radius_km:
            continue

        day_off = int(np.clip(round(rng.normal(peak_offset, std_days)), 0, max_offset))
        sowing_dt = sow_start + timedelta(days=day_off)
        cycle_days = int(rng.choice(cyc_variants, p=cyc_probs))

        placed_utm.append(poly_utm)
        # Reconstruir STRtree periódicamente o en cada inserción (200 ítems es instantáneo)
        tree = STRtree(placed_utm)

        lots.append(
            {
                "lot_id": f"sim_{campaign_start_year}_{len(lots) + 1:03d}",
                "zone_id": zone_id,
                "hectares": ha,
                "sowing_date": sowing_dt,
                "cycle_days": cycle_days,
                "cycle_days_assumption": False,
                "geometry_geojson": mapping(poly_wgs),
                "source": "simulated",
                "geometry_source": "simulated",
                "data_origin": "simulated",
                "owner_ref": "sim",
            }
        )

    if len(lots) < n:
        raise RuntimeError(f"Solo se pudieron ubicar {len(lots)} de {n} lotes sin solape.")
    return lots
