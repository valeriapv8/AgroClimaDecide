"""Generadores de GeoJSON para límites de zona, extent y lotes con semáforo."""

import json
from collections import defaultdict
from datetime import date, timedelta

import pandas as pd

from app.models import Lot
from app.services.engine.params import AgronomyConfig
from app.services.engine.phenology import stage_for
from app.services.engine.risk import lot_risk
from app.services.engine.water_balance import run_water_balance


def zone_boundary_geojson(zone: dict) -> dict:
    """Devuelve el bounding box de la zona como GeoJSON Feature (Polygon)."""
    min_lon, min_lat, max_lon, max_lat = [float(x) for x in zone["bbox"]]
    return {
        "type": "Feature",
        "properties": {
            "zone_id": zone["id"],
            "name": zone["name"],
        },
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [
                    [min_lon, min_lat],
                    [max_lon, min_lat],
                    [max_lon, max_lat],
                    [min_lon, max_lat],
                    [min_lon, min_lat],
                ]
            ],
        },
    }


def lots_feature_collection(
    lots: list[Lot],
    climate_df: pd.DataFrame,
    as_of_date: date,
    cfg: AgronomyConfig,
) -> dict:
    """Construye un GeoJSON FeatureCollection con riesgo y etapa por lote a `as_of_date`."""
    if not lots:
        return {"type": "FeatureCollection", "features": []}

    df = climate_df.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date
    latest_clim = max(df["date"])
    eval_date = min(as_of_date, latest_clim)

    # Agrupar evaluación de riesgo/etapa por (sowing_date, cycle_days)
    groups: dict[tuple[date, int], tuple[str | None, str]] = {}
    unique_keys = {(l.sowing_date, l.cycle_days) for l in lots}
    for sow_date, cyc in unique_keys:
        st = stage_for(sow_date, cyc, eval_date, cfg)
        if eval_date < sow_date:
            risk_lvl = "green"
        else:
            end_d = min(eval_date, sow_date + timedelta(days=cyc))
            wb = run_water_balance(df, sow_date, cycle_days=cyc, cfg=cfg, end_date=end_d)
            risk_lvl = lot_risk(wb, end_d, cfg=cfg).level
        groups[(sow_date, cyc)] = (st.stage_id, risk_lvl)

    features = []
    for lot in lots:
        stage_id, risk_lvl = groups[(lot.sowing_date, lot.cycle_days)]
        features.append(
            {
                "type": "Feature",
                "id": lot.id,
                "geometry": json.loads(lot.geometry_geojson),
                "properties": {
                    "lot_id": lot.id,
                    "risk_level": risk_lvl,
                    "stage": stage_id or "pre_sowing",
                    "hectares": lot.hectares,
                    "sowing_date": lot.sowing_date.isoformat(),
                    "data_origin": lot.data_origin,
                    "geometry_source": lot.geometry_source,
                },
            }
        )

    return {"type": "FeatureCollection", "features": features}
