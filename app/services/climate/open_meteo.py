"""Proveedor climático Open-Meteo (Historical Archive API y Forecast API).

Documentación oficial consultada:
- Historical Weather API: https://open-meteo.com/en/docs/historical-weather-api
- Forecast API: https://open-meteo.com/en/docs

Notas verificadas:
- Historical Archive (ERA5 desde 1940-01-01; ERA5-Land desde 1950-01-01; retraso de ~5 días).
- Límites de uso gratuito (no comercial): 600 req/min, 5,000 req/hora, 10,000 req/día.
- Licencia de datos: CC BY 4.0 (requiere atribución a Open-Meteo / Copernicus ERA5).
- Variables diarias exactas: precipitation_sum, temperature_2m_max, temperature_2m_min,
  et0_fao_evapotranspiration.
"""

from datetime import date, timedelta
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

OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_DAILY_VARS = [
    "precipitation_sum",
    "temperature_2m_max",
    "temperature_2m_min",
    "et0_fao_evapotranspiration",
]
OPEN_METEO_TIMEZONE = "America/La_Paz"
OPEN_METEO_FIXTURE_NAME = "san_julian_daily_open_meteo.csv"


def parse_open_meteo_response(payload: dict, metadata: ClimateMetadata) -> pd.DataFrame:
    """Convierte la respuesta JSON de Open-Meteo al DataFrame diario normalizado."""
    daily = payload.get("daily")
    if not daily or "time" not in daily:
        raise ClimateServiceError("Respuesta inválida de Open-Meteo: falta el bloque 'daily.time'.")

    df = pd.DataFrame(
        {
            "date": daily["time"],
            "rain_mm": daily.get("precipitation_sum", np.nan),
            "t_max_c": daily.get("temperature_2m_max", np.nan),
            "t_min_c": daily.get("temperature_2m_min", np.nan),
            "et0_mm": daily.get("et0_fao_evapotranspiration", np.nan),
            "soil_wetness_root": np.nan,
        }
    )
    return normalize_daily_dataframe(df, metadata)


class OpenMeteoProvider(ClimateProvider):
    """Proveedor asíncrono para Open-Meteo Archive y Forecast con caché y modo offline."""

    provider_name = "open_meteo"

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
        """Obtiene clima diario de Open-Meteo desde fixture, caché o API."""
        if start > end:
            raise ClimateServiceError(f"Rango de fechas inválido: {start} > {end}.")

        if self.offline_mode:
            return read_fixture_daily(
                fixtures_dir=self.fixtures_dir,
                fixture_filename=OPEN_METEO_FIXTURE_NAME,
                provider=self.provider_name,
                start=start,
                end=end,
            )

        archive_cutoff = date.today() - timedelta(days=5)
        is_forecast = end > archive_cutoff
        cache_path = build_cache_path(
            cache_dir=self.cache_dir,
            provider=self.provider_name,
            lat=lat,
            lon=lon,
            start=start,
            end=end,
            is_forecast=is_forecast,
        )

        cached = read_cached_daily(cache_path, is_forecast=is_forecast)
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

        async with httpx.AsyncClient(transport=self.transport, timeout=30.0) as client:
            if start <= archive_cutoff:
                hist_end = min(end, archive_cutoff)
                for chunk_start, chunk_end in iter_date_chunks(start, hist_end, years_per_chunk=10):
                    params = {
                        "latitude": lat,
                        "longitude": lon,
                        "start_date": chunk_start.isoformat(),
                        "end_date": chunk_end.isoformat(),
                        "daily": ",".join(OPEN_METEO_DAILY_VARS),
                        "timezone": OPEN_METEO_TIMEZONE,
                    }
                    resp = await request_with_backoff(
                        lambda p=params: client.get(OPEN_METEO_ARCHIVE_URL, params=p),
                        provider_label="Open-Meteo Archive",
                        base_delay_seconds=self.backoff_base_seconds,
                    )
                    frames.append(parse_open_meteo_response(resp.json(), meta_api))

            if end > archive_cutoff:
                fc_start = max(start, archive_cutoff + timedelta(days=1))
                params = {
                    "latitude": lat,
                    "longitude": lon,
                    "start_date": fc_start.isoformat(),
                    "end_date": end.isoformat(),
                    "daily": ",".join(OPEN_METEO_DAILY_VARS),
                    "timezone": OPEN_METEO_TIMEZONE,
                }
                resp = await request_with_backoff(
                    lambda p=params: client.get(OPEN_METEO_FORECAST_URL, params=p),
                    provider_label="Open-Meteo Forecast",
                    base_delay_seconds=self.backoff_base_seconds,
                )
                frames.append(parse_open_meteo_response(resp.json(), meta_api))

        combined = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        normalized = normalize_daily_dataframe(combined, meta_api)
        write_cached_daily(cache_path, normalized, provider=self.provider_name, fetched_at=fetched_at)
        return normalized
