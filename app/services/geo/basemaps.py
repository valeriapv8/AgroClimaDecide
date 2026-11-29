"""Configuración de mapas base, vista inicial y leyenda traducida por idioma."""

from app.i18n import get_labels
from app.settings import load_map_config, load_zones_config


def build_map_config(zone_id: str, lang: str = "es") -> dict:
    """Construye la respuesta de configuración del mapa para una zona e idioma."""
    zones = load_zones_config().get("zones", {})
    if zone_id not in zones:
        raise ValueError(f"Zona '{zone_id}' no encontrada.")
    zone = zones[zone_id]

    map_cfg = load_map_config()
    labels = get_labels(lang)

    basemaps = []
    for key, bm in map_cfg.get("basemaps", {}).items():
        basemaps.append(
            {
                "id": bm["id"],
                "label": bm.get("label", {}).get(lang) or labels["map_views"].get(key, key),
                "tile_url_template": bm["tile_url_template"],
                "attribution": bm["attribution"],
                "max_zoom": bm.get("max_zoom", 18),
                "required": bm.get("priority") == "required",
            }
        )

    return {
        "zone_id": zone_id,
        "lang": lang,
        "initial_view": {
            "center": [float(zone["center"]["lon"]), float(zone["center"]["lat"])],
            "zoom": zone.get("initial_view", {}).get("zoom", 10),
            "pitch": zone.get("initial_view", {}).get("pitch", 0),
            "bearing": zone.get("initial_view", {}).get("bearing", 0),
        },
        "basemaps": basemaps,
        "legend": {
            "title": labels["map_legend"]["title"],
            "levels": [
                {"level": "green", "label": labels["map_legend"]["green"]},
                {"level": "yellow", "label": labels["map_legend"]["yellow"]},
                {"level": "red", "label": labels["map_legend"]["red"]},
            ],
        },
    }
