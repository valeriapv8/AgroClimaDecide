"""Endpoint GET /zones para listar zonas productivas configuradas."""

from fastapi import APIRouter

from app.settings import load_zones_config

router = APIRouter(tags=["zones"])


@router.get("/zones")
def list_zones() -> dict:
    """Devuelve las zonas configuradas en config/zones.yaml."""
    cfg = load_zones_config()
    zones = []
    for z in cfg.get("zones", {}).values():
        zones.append(
            {
                "id": z["id"],
                "name": z["name"],
                "department": z.get("department"),
                "country": z.get("country"),
                "center": z["center"],
                "bbox": z["bbox"],
                "lot_radius_km": z.get("lot_radius_km"),
                "climate_point_note": z.get("climate_point_note"),
            }
        )
    return {"default_zone": cfg.get("default_zone"), "zones": zones}
