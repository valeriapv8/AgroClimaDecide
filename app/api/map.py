"""Endpoints de mapa (/map/config, boundary, extent, lots.geojson)."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_lang
from app.db import get_db
from app.models import Lot
from app.services.climate.open_meteo import OpenMeteoProvider
from app.services.engine.params import load_agronomy_params
from app.services.geo.basemaps import build_map_config
from app.services.geo.geojson import lots_feature_collection, zone_boundary_geojson
from app.settings import load_zones_config

router = APIRouter(prefix="/map", tags=["map"])


def _get_zone_or_404(zone_id: str) -> dict:
    zones = load_zones_config().get("zones", {})
    if zone_id not in zones:
        raise HTTPException(status_code=404, detail=f"Zona '{zone_id}' no encontrada.")
    return zones[zone_id]


@router.get("/config")
def get_map_config(
    zone: str = Query(default="san_julian"),
    lang: str = Depends(get_lang),
) -> dict:
    """Devuelve configuración de vistas del mapa, atribuciones y leyenda traducida."""
    _get_zone_or_404(zone)
    return build_map_config(zone, lang=lang)


@router.get("/zones/{zone_id}/boundary.geojson")
def get_zone_boundary(zone_id: str) -> dict:
    """Devuelve el bounding box de la zona como GeoJSON Feature."""
    zone = _get_zone_or_404(zone_id)
    return zone_boundary_geojson(zone)


@router.get("/zones/{zone_id}/extent")
def get_zone_extent(zone_id: str) -> dict:
    """Devuelve el bbox y centro de la zona para encuadrar el mapa."""
    zone = _get_zone_or_404(zone_id)
    return {"zone_id": zone_id, "bbox": zone["bbox"], "center": zone["center"]}


@router.get("/zones/{zone_id}/lots.geojson")
async def get_zone_lots_geojson(
    zone_id: str,
    as_of: date | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    """Devuelve FeatureCollection GeoJSON con los lotes y su semáforo a `as_of`."""
    zone = _get_zone_or_404(zone_id)
    lots = list(db.scalars(select(Lot).where(Lot.zone_id == zone_id)).all())

    lat = float(zone["center"]["lat"])
    lon = float(zone["center"]["lon"])
    provider = OpenMeteoProvider(offline_mode=True)
    df_clim = await provider.get_daily(lat, lon, date(1981, 1, 1), date(2026, 12, 31))
    eval_date = as_of or max(df_clim["date"])

    cfg = load_agronomy_params()
    return lots_feature_collection(lots, df_clim, eval_date, cfg)
