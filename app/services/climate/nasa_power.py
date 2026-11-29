"""Proveedor climático NASA POWER (Daily Point API, comunidad agroclimática AG).

Documentación oficial consultada:
- Temporal Daily API: https://power.larc.nasa.gov/docs/services/api/temporal/daily/

Notas verificadas:
- Rango histórico disponible: desde 1981-01-01 (reanalysis MERRA-2).
- Parámetros diarios exactos:
  - PRECTOTCORR: precipitación total corregida en superficie (mm/día)
  - T2M_MAX: temperatura máxima a 2 m (°C)
  - T2M_MIN: temperatura mínima a 2 m (°C)
  - GWETROOT: humedad de suelo en zona radicular (fracción 0 a 1)
- Valor centinela de dato faltante: -999 / -999.0 (se convierte a NaN).
- Atribución: datos obtenidos del proyecto NASA Langley Research Center (LaRC) POWER,
  financiado por NASA Earth Science/Applied Science Program.
"""

from datetime import date
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

from app.services.climate.base import (
    ClimateMetadata,
    ClimateProvider,
    ClimateServiceError,
    normalize_daily_dataframe,
    utc_now_iso,
)
from app.services.climate.cache import (
    build_cache_path,
    iter_date_chunks,
    read_cached_daily,
    read_fixture_daily,
    request_with_backoff,
    write_cached_daily,
)
from app.settings import DATA_DIR, get_settings

NASA_POWER_DAILY_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"
NASA_POWER_PARAMS = ["PRECTOTCORR", "T2M_MAX", "T2M_MIN", "GWETROOT"]
NASA_POWER_MIN_DATE = date(1981, 1, 1)
NASA_POWER_DEFAULT_FILL = -999.0
NASA_POWER_FIXTURE_NAME = "san_julian_daily_nasa_power.csv"


def parse_nasa_power_response(payload: dict, metadata: ClimateMetadata) -> pd.DataFrame:
    """Convierte la respuesta JSON de NASA POWER al DataFrame diario normalizado."""
    properties = payload.get("properties", {})
    parameters = properties.get("parameter")
    if not parameters:
        raise ClimateServiceError("Respuesta inválida de NASA POWER: falta 'properties.parameter'.")

    fill_value = float(payload.get("header", {}).get("fill_value", NASA_POWER_DEFAULT_FILL))

    first_series = next(iter(parameters.values()), {})
    if not first_series:
        raise ClimateServiceError("Respuesta vacía de NASA POWER: no contiene fechas.")

    dates = sorted(first_series.keys())
    rows = []
    for yyyymmdd in dates:
        iso_date = f"{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"
        rows.append(
            {
                "date": iso_date,
                "rain_mm": parameters.get("PRECTOTCORR", {}).get(yyyymmdd, np.nan),
                "t_max_c": parameters.get("T2M_MAX", {}).get(yyyymmdd, np.nan),
                "t_min_c": parameters.get("T2M_MIN", {}).get(yyyymmdd, np.nan),
                "et0_mm": np.nan,
                "soil_wetness_root": parameters.get("GWETROOT", {}).get(yyyymmdd, np.nan),
            }
        )

    df = pd.DataFrame(rows)
    for col in ("rain_mm", "t_max_c", "t_min_c", "soil_wetness_root"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
        df.loc[df[col] == fill_value, col] = np.nan
        df.loc[df[col] == NASA_POWER_DEFAULT_FILL, col] = np.nan

    return normalize_daily_dataframe(df, metadata)


class NasaPowerProvider(ClimateProvider):
    """Proveedor asíncrono para NASA POWER Daily Point API con caché y modo offline."""

    provider_name = "nasa_power"

    def __init__(
        self,
        cache_dir: Path | None = None,
        fixtures_dir: Path | None = None,
        offline_mode: bool | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        backoff_base_seconds: float = 0.5,
    ) -> None:
        settings = get_settings()
        self.cache_dir = Path(cache_dir or settings.cache_dir)
        self.fixtures_dir = Path(fixtures_dir or (DATA_DIR / "fixtures" / "climate"))
        self.offline_mode = settings.offline_mode if offline_mode is None else offline_mode
        self.transport = transport
        self.backoff_base_seconds = backoff_base_seconds

    async def get_daily(
        self,
        lat: float,
        lon: float,
        start: date,
        end: date,
    ) -> pd.DataFrame:
        """Obtiene clima diario de NASA POWER desde fixture, caché o API."""
        if start > end:
            raise ClimateServiceError(f"Rango de fechas inválido: {start} > {end}.")
        if start < NASA_POWER_MIN_DATE:
            raise ClimateServiceError(
                f"NASA POWER solo dispone de datos desde {NASA_POWER_MIN_DATE.isoformat()} (solicitado: {start})."
            )

        if self.offline_mode:
            return read_fixture_daily(
                fixtures_dir=self.fixtures_dir,
                fixture_filename=NASA_POWER_FIXTURE_NAME,
                provider=self.provider_name,
                start=start,
                end=end,
            )

        cache_path = build_cache_path(
            cache_dir=self.cache_dir,
            provider=self.provider_name,
            lat=lat,
            lon=lon,
            start=start,
            end=end,
            is_forecast=False,
        )

        cached = read_cached_daily(cache_path, is_forecast=False)
        if cached is not None:
            return cached

        frames: list[pd.DataFrame] = []
        fetched_at = utc_now_iso()
        meta_api = ClimateMetadata(
            provider=self.provider_name,
            data_origin="real",
            served_from="api",
            fetched_at=fetched_at,
        )

        async with httpx.AsyncClient(transport=self.transport, timeout=45.0) as client:
            for chunk_start, chunk_end in iter_date_chunks(start, end, years_per_chunk=10):
                params = {
                    "parameters": ",".join(NASA_POWER_PARAMS),
                    "community": "AG",
                    "longitude": lon,
                    "latitude": lat,
                    "start": chunk_start.strftime("%Y%m%d"),
                    "end": chunk_end.strftime("%Y%m%d"),
                    "format": "JSON",
                }
                resp = await request_with_backoff(
                    lambda p=params: client.get(NASA_POWER_DAILY_URL, params=p),
                    provider_label="NASA POWER",
                    base_delay_seconds=self.backoff_base_seconds,
                )
                frames.append(parse_nasa_power_response(resp.json(), meta_api))

        combined = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        normalized = normalize_daily_dataframe(combined, meta_api)
        write_cached_daily(cache_path, normalized, provider=self.provider_name, fetched_at=fetched_at)
        return normalized
