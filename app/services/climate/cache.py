"""Caché en disco, lectura de fixtures offline y reintentos con backoff exponencial."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import TypeVar

import httpx
import pandas as pd

from app.services.climate.base import (
    ClimateMetadata,
    ClimateServiceError,
    normalize_daily_dataframe,
    utc_now_iso,
)

T = TypeVar("T")

FORECAST_TTL_SECONDS = 3 * 3600  # 3 horas para pronóstico


def build_cache_path(
    cache_dir: Path,
    provider: str,
    lat: float,
    lon: float,
    start: date,
    end: date,
    is_forecast: bool = False,
) -> Path:
    """Construye la ruta de caché en disco: proveedor + lat/lon redondeadas + rango."""
    kind = "forecast" if is_forecast else "history"
    filename = f"{provider}_{kind}_{lat:.4f}_{lon:.4f}_{start.isoformat()}_{end.isoformat()}.json"
    return cache_dir / filename


def read_cached_daily(
    cache_path: Path,
    is_forecast: bool = False,
    ttl_seconds: int = FORECAST_TTL_SECONDS,
) -> pd.DataFrame | None:
    """Lee un DataFrame cacheado en disco si existe y no ha caducado."""
    if not cache_path.exists():
        return None

    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        meta_raw = payload["metadata"]
        fetched_at = datetime.fromisoformat(meta_raw["fetched_at"])
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.replace(tzinfo=timezone.utc)
    except (OSError, KeyError, ValueError) as exc:
        raise ClimateServiceError(f"Error al leer archivo de caché '{cache_path}': {exc}") from exc

    if is_forecast:
        age = (datetime.now(timezone.utc) - fetched_at).total_seconds()
        if age > ttl_seconds:
            return None

    df = pd.DataFrame(payload.get("records", []))
    if df.empty:
        df = pd.DataFrame(columns=["date", "rain_mm", "t_max_c", "t_min_c", "et0_mm", "soil_wetness_root"])

    metadata = ClimateMetadata(
        provider=meta_raw["provider"],
        data_origin="real",
        served_from="cache",
        fetched_at=meta_raw["fetched_at"],
    )
    return normalize_daily_dataframe(df, metadata)


def write_cached_daily(
    cache_path: Path,
    df: pd.DataFrame,
    provider: str,
    fetched_at: str | None = None,
) -> None:
    """Guarda en disco el DataFrame diario junto con sus metadatos."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    ts = fetched_at or df.attrs.get("fetched_at") or utc_now_iso()

    serializable = df.copy()
    serializable["date"] = serializable["date"].astype(str)
    records = json.loads(serializable.to_json(orient="records"))

    payload = {
        "metadata": {
            "provider": provider,
            "data_origin": "real",
            "fetched_at": ts,
        },
        "records": records,
    }
    cache_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def read_fixture_daily(
    fixtures_dir: Path,
    fixture_filename: str,
    provider: str,
    start: date,
    end: date,
) -> pd.DataFrame:
    """Lee datos diarios desde un fixture CSV local en modo OFFLINE_MODE=true."""
    fixture_path = fixtures_dir / fixture_filename
    if not fixture_path.exists():
        raise ClimateServiceError(
            f"OFFLINE_MODE activo, pero falta el archivo fixture requerido: {fixture_path}"
        )

    try:
        df = pd.read_csv(fixture_path)
    except Exception as exc:
        raise ClimateServiceError(
            f"No se pudo leer el fixture climático '{fixture_path}': {exc}"
        ) from exc

    if df.empty:
        raise ClimateServiceError(f"El archivo fixture '{fixture_path}' está vacío.")

    df["date"] = pd.to_datetime(df["date"]).dt.date
    sliced = df[(df["date"] >= start) & (df["date"] <= end)].copy()

    metadata = ClimateMetadata(
        provider=provider,
        data_origin="real",
        served_from="fixture",
        fetched_at=utc_now_iso(),
    )
    return normalize_daily_dataframe(sliced, metadata)


def iter_date_chunks(start: date, end: date, years_per_chunk: int = 10) -> list[tuple[date, date]]:
    """Divide un rango largo de fechas en tramos (por defecto décadas) para descargas educadas."""
    if start > end:
        return []

    chunks: list[tuple[date, date]] = []
    cur_start = start
    while cur_start <= end:
        target_year = cur_start.year + years_per_chunk - 1
        cur_end = min(end, date(target_year, 12, 31))
        chunks.append((cur_start, cur_end))
        cur_start = cur_end + timedelta(days=1)
    return chunks


async def request_with_backoff(
    fn: Callable[[], Awaitable[httpx.Response]],
    provider_label: str,
    max_retries: int = 3,
    base_delay_seconds: float = 0.5,
) -> httpx.Response:
    """Ejecuta una petición HTTP async con reintentos y backoff exponencial ante 5xx/429/red."""
    last_error: str = ""
    for attempt in range(max_retries + 1):
        try:
            response = await fn()
            if response.status_code < 400:
                return response

            is_retryable = response.status_code >= 500 or response.status_code == 429
            last_error = f"HTTP {response.status_code}: {response.text[:200]}"
            if not is_retryable or attempt == max_retries:
                raise ClimateServiceError(
                    f"Error al consultar {provider_label}: {last_error}"
                )
        except httpx.RequestError as exc:
            last_error = str(exc)
            if attempt == max_retries:
                raise ClimateServiceError(
                    f"Fallo de conexión con {provider_label} tras {max_retries + 1} intentos: {last_error}"
                ) from exc

        delay = base_delay_seconds * (2**attempt)
        await asyncio.sleep(delay)

    raise ClimateServiceError(f"Error inesperado al consultar {provider_label}: {last_error}")
