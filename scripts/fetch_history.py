"""Descarga el histórico diario (1981-hoy) de San Julián para fixtures offline.

Uso:
    .venv\\Scripts\\python.exe scripts/fetch_history.py
"""

import asyncio
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.services.climate.base import utc_now_iso  # noqa: E402
from app.services.climate.nasa_power import (  # noqa: E402
    NASA_POWER_DAILY_URL,
    NASA_POWER_FIXTURE_NAME,
    NASA_POWER_PARAMS,
    NasaPowerProvider,
)
from app.services.climate.open_meteo import (  # noqa: E402
    OPEN_METEO_ARCHIVE_URL,
    OPEN_METEO_DAILY_VARS,
    OPEN_METEO_FIXTURE_NAME,
    OPEN_METEO_TIMEZONE,
    OpenMeteoProvider,
)
from app.settings import DATA_DIR, load_zones_config  # noqa: E402


def _compute_missing_pct(df: pd.DataFrame) -> dict[str, float]:
    value_cols = ["rain_mm", "t_max_c", "t_min_c", "et0_mm", "soil_wetness_root"]
    if df.empty:
        return {col: 100.0 for col in value_cols}
    return {
        col: round(float(df[col].isna().mean() * 100.0), 4)
        for col in value_cols
    }


async def main() -> None:
    zones_cfg = load_zones_config()
    san_julian = zones_cfg["zones"]["san_julian"]
    lat = float(san_julian["center"]["lat"])
    lon = float(san_julian["center"]["lon"])

    start = date(1981, 1, 1)
    # Open-Meteo Archive tiene ~5 días de retraso respecto a la fecha actual
    end = date.today() - timedelta(days=5)

    fixtures_dir = DATA_DIR / "fixtures" / "climate"
    fixtures_dir.mkdir(parents=True, exist_ok=True)

    om_provider = OpenMeteoProvider(offline_mode=False)
    np_provider = NasaPowerProvider(offline_mode=False)

    print(f"Descargando Open-Meteo ({lat}, {lon}) de {start} a {end}...")
    df_om = await om_provider.get_daily(lat=lat, lon=lon, start=start, end=end)
    om_path = fixtures_dir / OPEN_METEO_FIXTURE_NAME
    df_om.to_csv(om_path, index=False)

    print(f"Descargando NASA POWER ({lat}, {lon}) de {start} a {end}...")
    df_np = await np_provider.get_daily(lat=lat, lon=lon, start=start, end=end)
    np_path = fixtures_dir / NASA_POWER_FIXTURE_NAME
    df_np.to_csv(np_path, index=False)

    manifest = {
        "zone_id": "san_julian",
        "coordinates": {"lat": lat, "lon": lon},
        "downloaded_at": utc_now_iso(),
        "providers": {
            "open_meteo": {
                "provider": "open_meteo",
                "file": OPEN_METEO_FIXTURE_NAME,
                "url": OPEN_METEO_ARCHIVE_URL,
                "parameters": {
                    "latitude": lat,
                    "longitude": lon,
                    "daily": OPEN_METEO_DAILY_VARS,
                    "timezone": OPEN_METEO_TIMEZONE,
                },
                "actual_range": {
                    "start": str(df_om["date"].min()),
                    "end": str(df_om["date"].max()),
                },
                "rows": int(len(df_om)),
                "missing_pct": _compute_missing_pct(df_om),
                "license": "CC BY 4.0 (datos no comerciales gratuitos; uso comercial requiere plan pago)",
                "attribution": "Weather data by Open-Meteo.com (ERA5 / Copernicus)",
            },
            "nasa_power": {
                "provider": "nasa_power",
                "file": NASA_POWER_FIXTURE_NAME,
                "url": NASA_POWER_DAILY_URL,
                "parameters": {
                    "latitude": lat,
                    "longitude": lon,
                    "community": "AG",
                    "parameters": NASA_POWER_PARAMS,
                    "format": "JSON",
                },
                "actual_range": {
                    "start": str(df_np["date"].min()),
                    "end": str(df_np["date"].max()),
                },
                "rows": int(len(df_np)),
                "missing_pct": _compute_missing_pct(df_np),
                "license": "Dominio público / acceso abierto NASA Earth Science",
                "attribution": (
                    "Data obtained from the NASA Langley Research Center (LaRC) POWER Project "
                    "funded through the NASA Earth Science/Applied Science Program."
                ),
            },
        },
    }

    manifest_path = fixtures_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Fixtures guardados en {fixtures_dir}")


if __name__ == "__main__":
    asyncio.run(main())
