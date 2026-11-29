"""Pruebas sin red para proveedores climáticos, caché, fixtures offline y reintentos."""

from datetime import date, timedelta
from pathlib import Path

import httpx
import numpy as np
import pytest

from app.services.climate.base import DAILY_COLUMNS, ClimateServiceError
from app.services.climate.nasa_power import NASA_POWER_FIXTURE_NAME, NasaPowerProvider
from app.services.climate.open_meteo import OPEN_METEO_FIXTURE_NAME, OpenMeteoProvider


def _open_meteo_payload(dates: list[str]) -> dict:
    return {
        "daily": {
            "time": dates,
            "precipitation_sum": [12.5 for _ in dates],
            "temperature_2m_max": [31.2 for _ in dates],
            "temperature_2m_min": [21.0 for _ in dates],
            "et0_fao_evapotranspiration": [4.3 for _ in dates],
        }
    }


def _nasa_power_payload(dates_yyyymmdd: list[str], with_sentinel: bool = False) -> dict:
    rain = {d: (-999.0 if (with_sentinel and i == 1) else 8.4) for i, d in enumerate(dates_yyyymmdd)}
    tmax = {d: 32.0 for d in dates_yyyymmdd}
    tmin = {d: (-999 if (with_sentinel and i == 1) else 20.5) for i, d in enumerate(dates_yyyymmdd)}
    gwet = {d: 0.62 for d in dates_yyyymmdd}
    return {
        "header": {"fill_value": -999.0},
        "properties": {
            "parameter": {
                "PRECTOTCORR": rain,
                "T2M_MAX": tmax,
                "T2M_MIN": tmin,
                "GWETROOT": gwet,
            }
        },
    }


async def test_open_meteo_parse_and_metadata(tmp_path: Path):
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_open_meteo_payload(["2024-01-01", "2024-01-02"]))

    provider = OpenMeteoProvider(
        cache_dir=tmp_path / "cache",
        offline_mode=False,
        transport=httpx.MockTransport(handler),
    )
    df = await provider.get_daily(-16.9105, -62.6154, date(2024, 1, 1), date(2024, 1, 2))

    assert calls == 1
    assert list(df.columns) == DAILY_COLUMNS
    assert len(df) == 2
    assert df.loc[0, "date"] == date(2024, 1, 1)
    assert df.loc[0, "rain_mm"] == pytest.approx(12.5)
    assert df.loc[0, "et0_mm"] == pytest.approx(4.3)
    assert np.isnan(df.loc[0, "soil_wetness_root"])
    assert df.attrs["provider"] == "open_meteo"
    assert df.attrs["data_origin"] == "real"
    assert df.attrs["served_from"] == "api"


async def test_nasa_power_sentinel_to_nan(tmp_path: Path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_nasa_power_payload(["20240101", "20240102"], with_sentinel=True),
        )

    provider = NasaPowerProvider(
        cache_dir=tmp_path / "cache",
        offline_mode=False,
        transport=httpx.MockTransport(handler),
    )
    df = await provider.get_daily(-16.9105, -62.6154, date(2024, 1, 1), date(2024, 1, 2))

    assert list(df.columns) == DAILY_COLUMNS
    assert df.loc[0, "rain_mm"] == pytest.approx(8.4)
    assert np.isnan(df.loc[1, "rain_mm"])
    assert np.isnan(df.loc[1, "t_min_c"])
    assert np.isnan(df.loc[0, "et0_mm"])
    assert df.loc[0, "soil_wetness_root"] == pytest.approx(0.62)
    assert df.attrs["provider"] == "nasa_power"


async def test_second_call_uses_disk_cache_without_network(tmp_path: Path):
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_open_meteo_payload(["2024-02-01", "2024-02-02"]))

    provider = OpenMeteoProvider(
        cache_dir=tmp_path / "cache",
        offline_mode=False,
        transport=httpx.MockTransport(handler),
    )
    first = await provider.get_daily(-16.9105, -62.6154, date(2024, 2, 1), date(2024, 2, 2))
    second = await provider.get_daily(-16.9105, -62.6154, date(2024, 2, 1), date(2024, 2, 2))

    assert calls == 1
    assert first.attrs["served_from"] == "api"
    assert second.attrs["served_from"] == "cache"
    assert len(second) == 2


async def test_offline_mode_reads_fixtures_and_errors_if_missing(tmp_path: Path):
    fixtures_dir = tmp_path / "fixtures"
    fixtures_dir.mkdir(parents=True)
    csv_path = fixtures_dir / OPEN_METEO_FIXTURE_NAME
    csv_path.write_text(
        "date,rain_mm,t_max_c,t_min_c,et0_mm,soil_wetness_root\n"
        "2024-01-10,0.0,33.1,22.4,5.1,\n"
        "2024-01-11,4.2,31.0,21.5,4.6,\n",
        encoding="utf-8",
    )

    def fail_if_called(request: httpx.Request) -> httpx.Response:
        raise AssertionError("No debe hacer peticiones de red en OFFLINE_MODE=true")

    om_offline = OpenMeteoProvider(
        fixtures_dir=fixtures_dir,
        offline_mode=True,
        transport=httpx.MockTransport(fail_if_called),
    )
    df = await om_offline.get_daily(-16.9105, -62.6154, date(2024, 1, 10), date(2024, 1, 11))
    assert len(df) == 2
    assert df.attrs["served_from"] == "fixture"
    assert df.attrs["data_origin"] == "real"

    np_offline = NasaPowerProvider(
        fixtures_dir=fixtures_dir,
        offline_mode=True,
        transport=httpx.MockTransport(fail_if_called),
    )
    with pytest.raises(ClimateServiceError) as exc_info:
        await np_offline.get_daily(-16.9105, -62.6154, date(2024, 1, 10), date(2024, 1, 11))
    assert NASA_POWER_FIXTURE_NAME in str(exc_info.value)


async def test_retry_with_backoff_on_5xx(tmp_path: Path):
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503, text="Service Unavailable")
        return httpx.Response(200, json=_nasa_power_payload(["20240301"]))

    provider = NasaPowerProvider(
        cache_dir=tmp_path / "cache",
        offline_mode=False,
        transport=httpx.MockTransport(handler),
        backoff_base_seconds=0.01,
    )
    df = await provider.get_daily(-16.9105, -62.6154, date(2024, 3, 1), date(2024, 3, 1))

    assert attempts == 3
    assert len(df) == 1
    assert df.loc[0, "rain_mm"] == pytest.approx(8.4)


async def test_forecast_routing_when_end_is_recent(tmp_path: Path):
    requested_urls: list[str] = []
    today = date.today()
    fc_start = today - timedelta(days=1)
    fc_end = today + timedelta(days=1)
    fc_dates = [(fc_start + timedelta(days=i)).isoformat() for i in range(3)]

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(200, json=_open_meteo_payload(fc_dates))

    provider = OpenMeteoProvider(
        cache_dir=tmp_path / "cache",
        offline_mode=False,
        transport=httpx.MockTransport(handler),
    )
    df = await provider.get_daily(-16.9105, -62.6154, fc_start, fc_end)

    assert len(requested_urls) == 1
    assert "api.open-meteo.com/v1/forecast" in requested_urls[0]
    assert len(df) == 3
