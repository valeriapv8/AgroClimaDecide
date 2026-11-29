"""Endpoints CRUD de lotes (/lots) con anonimización de owner_ref y evaluación puntual."""

import hashlib
import json
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Lot
from app.services.climate.open_meteo import OpenMeteoProvider
from app.services.engine.params import load_agronomy_params
from app.services.engine.phenology import stage_for
from app.services.engine.risk import LotRiskResult, lot_risk
from app.services.engine.water_balance import run_water_balance
from app.services.geo.geometry import point_to_square, validate_in_bbox
from app.settings import get_settings, load_zones_config

router = APIRouter(tags=["lots"])


def hash_owner_ref(owner_ref: str, salt: str) -> str:
    """Genera un hash SHA-256 con sal para anonimizar owner_ref."""
    return hashlib.sha256(f"{salt}:{owner_ref}".encode("utf-8")).hexdigest()


class LotCreateRequest(BaseModel):
    zone_id: str
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    hectares: float = Field(gt=0.0, le=5000.0)
    sowing_date: date
    cycle_days: int | None = Field(default=None, gt=0, le=300)
    source: Literal["web", "telegram"]
    owner_ref: str = Field(min_length=1, max_length=128)

    @field_validator("sowing_date")
    @classmethod
    def _validate_sowing_window(cls, v: date) -> date:
        today = date.today()
        if v > today + timedelta(days=30):
            raise ValueError("sowing_date no puede ser mayor a hoy + 30 días.")
        if v < today - timedelta(days=400):
            raise ValueError("sowing_date no puede ser anterior a hace 400 días.")
        return v


@router.post("/lots", status_code=201)
def create_lot(body: LotCreateRequest, db: Session = Depends(get_db)) -> dict:
    """Registra un lote nuevo con geometría point_buffer y owner_ref anonimizado."""
    zones = load_zones_config().get("zones", {})
    if body.zone_id not in zones:
        raise HTTPException(status_code=404, detail=f"Zona '{body.zone_id}' no encontrada.")
    zone = zones[body.zone_id]

    poly = point_to_square(body.lat, body.lon, body.hectares)
    try:
        warnings = validate_in_bbox(poly, zone)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    agro = load_agronomy_params()
    cycle_assumption = body.cycle_days is None
    cycle_days = body.cycle_days if body.cycle_days is not None else agro.crop.default_cycle_days

    settings = get_settings()
    hashed_owner = hash_owner_ref(body.owner_ref, settings.owner_ref_salt)

    lot = Lot(
        zone_id=body.zone_id,
        owner_ref=hashed_owner,
        hectares=body.hectares,
        sowing_date=body.sowing_date,
        cycle_days=cycle_days,
        cycle_days_assumption=cycle_assumption,
        geometry_geojson=json.dumps(poly),
        geometry_source="point_buffer",
        data_origin="real",
    )
    db.add(lot)
    db.commit()
    db.refresh(lot)

    return {
        "id": lot.id,
        "zone_id": lot.zone_id,
        "hectares": lot.hectares,
        "sowing_date": lot.sowing_date.isoformat(),
        "cycle_days": lot.cycle_days,
        "cycle_days_assumption": lot.cycle_days_assumption,
        "geometry_geojson": poly,
        "geometry_source": lot.geometry_source,
        "data_origin": lot.data_origin,
        "warnings": warnings,
    }


@router.get("/lots/{lot_id}")
async def get_lot(
    lot_id: int,
    as_of: date | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    """Devuelve el lote junto con su etapa fenológica y riesgo a `as_of`."""
    lot = db.get(Lot, lot_id)
    if lot is None:
        raise HTTPException(status_code=404, detail=f"Lote {lot_id} no encontrado.")

    zones = load_zones_config().get("zones", {})
    zone = zones[lot.zone_id]
    lat = float(zone["center"]["lat"])
    lon = float(zone["center"]["lon"])

    agro = load_agronomy_params()
    # Usar fixture/offline si está disponible para obtener la última fecha de la serie climática
    provider = OpenMeteoProvider(offline_mode=True)
    df_clim = await provider.get_daily(lat, lon, date(1981, 1, 1), date(2026, 12, 31))
    latest_clim_date = max(df_clim["date"])
    eval_date = as_of or latest_clim_date

    st = stage_for(lot.sowing_date, lot.cycle_days, eval_date, agro)
    harvest_date = lot.sowing_date + timedelta(days=lot.cycle_days)

    if eval_date < lot.sowing_date:
        risk_res = LotRiskResult(level="green", mean_stress_window=0.0, rain_3d_mm=0.0, reasons=["pre_sowing"])
    else:
        end_d = min(eval_date, harvest_date, latest_clim_date)
        if end_d < lot.sowing_date:
            risk_res = LotRiskResult(level="green", mean_stress_window=0.0, rain_3d_mm=0.0, reasons=["no_climate_yet"])
        else:
            wb = run_water_balance(df_clim, lot.sowing_date, cycle_days=lot.cycle_days, cfg=agro, end_date=end_d)
            risk_res = lot_risk(wb, end_d, cfg=agro)

    return {
        "id": lot.id,
        "zone_id": lot.zone_id,
        "hectares": lot.hectares,
        "sowing_date": lot.sowing_date.isoformat(),
        "cycle_days": lot.cycle_days,
        "cycle_days_assumption": lot.cycle_days_assumption,
        "geometry_geojson": json.loads(lot.geometry_geojson),
        "geometry_source": lot.geometry_source,
        "data_origin": lot.data_origin,
        "as_of": eval_date.isoformat(),
        "stage": st.model_dump(),
        "risk": risk_res.model_dump(),
    }


@router.delete("/lots/{lot_id}")
def delete_lot(lot_id: int, db: Session = Depends(get_db)) -> dict:
    """Elimina un lote por id."""
    lot = db.get(Lot, lot_id)
    if lot is None:
        raise HTTPException(status_code=404, detail=f"Lote {lot_id} no encontrado.")
    db.delete(lot)
    db.commit()
    return {"deleted": True, "id": lot_id}
