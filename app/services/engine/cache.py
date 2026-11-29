"""Caché persistente en disco para F_clim y caché LRU en memoria para curvas de cosecha."""

import hashlib
import json
from collections import OrderedDict
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from app.services.engine.params import AgronomyConfig
from app.settings import DATA_DIR, get_settings

CACHE_STATS = {
    "f_clim_computes": 0,
    "curve_computes": 0,
}

_CURVE_LRU: OrderedDict[str, Any] = OrderedDict()
_CURVE_LRU_MAXSIZE = 128


def reset_cache_stats() -> None:
    """Reinicia contadores y caché LRU en memoria (útil en tests)."""
    CACHE_STATS["f_clim_computes"] = 0
    CACHE_STATS["curve_computes"] = 0
    _CURVE_LRU.clear()


def compute_agronomy_hash(cfg: AgronomyConfig) -> str:
    """Hash corto de los parámetros agronómicos para invalidación automática."""
    raw = cfg.model_dump_json()
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def compute_climate_hash(df: pd.DataFrame) -> str:
    """Hash rápido de la serie climática observada."""
    if df.empty:
        return "empty"
    dates = pd.to_datetime(df["date"]).dt.date
    min_d = str(dates.min())
    max_d = str(dates.max())
    rain_sum = round(float(df["rain_mm"].fillna(0.0).sum()), 4)
    et0_sum = round(float(df["et0_mm"].fillna(0.0).sum()), 4)
    sig = f"{len(df)}|{min_d}|{max_d}|{rain_sum}|{et0_sum}"
    return hashlib.sha256(sig.encode("utf-8")).hexdigest()[:16]


def compute_lots_hash(lots: list[Any]) -> str:
    """Hash determinista de la lista de lotes."""
    items = sorted(
        (str(l.lot_id), round(float(l.hectares), 4), str(l.sowing_date), int(l.cycle_days or 0))
        for l in lots
    )
    raw = json.dumps(items, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _f_clim_cache_path(
    sowing_date: date,
    cycle_days: int,
    awc_mm: float,
    agronomy_hash: str,
    climate_hash: str,
    cache_dir: Path | None = None,
) -> Path:
    base = Path(cache_dir or get_settings().cache_dir) / "f_clim"
    key = (
        f"{sowing_date.strftime('%m%d')}_{cycle_days}_{awc_mm:.1f}_"
        f"{agronomy_hash}_{climate_hash}.json"
    )
    return base / key


def get_cached_f_clim(
    sowing_date: date,
    cycle_days: int,
    awc_mm: float,
    agronomy_hash: str,
    climate_hash: str,
    cache_dir: Path | None = None,
) -> float | None:
    """Lee F_clim desde disco si existe."""
    path = _f_clim_cache_path(
        sowing_date, cycle_days, awc_mm, agronomy_hash, climate_hash, cache_dir=cache_dir
    )
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return float(data["f_clim"])
    except (OSError, KeyError, ValueError):
        return None


def set_cached_f_clim(
    sowing_date: date,
    cycle_days: int,
    awc_mm: float,
    agronomy_hash: str,
    climate_hash: str,
    f_clim: float,
    cache_dir: Path | None = None,
) -> None:
    """Guarda F_clim en disco."""
    path = _f_clim_cache_path(
        sowing_date, cycle_days, awc_mm, agronomy_hash, climate_hash, cache_dir=cache_dir
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "sowing_mmdd": sowing_date.strftime("%m-%d"),
        "cycle_days": cycle_days,
        "awc_mm": awc_mm,
        "agronomy_hash": agronomy_hash,
        "climate_hash": climate_hash,
        "f_clim": f_clim,
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def get_cached_curve(key: str) -> Any | None:
    """Lee resultado de curva desde caché LRU en memoria."""
    if key not in _CURVE_LRU:
        return None
    _CURVE_LRU.move_to_end(key)
    return _CURVE_LRU[key]


def set_cached_curve(key: str, value: Any) -> None:
    """Almacena resultado de curva en caché LRU en memoria."""
    _CURVE_LRU[key] = value
    _CURVE_LRU.move_to_end(key)
    while len(_CURVE_LRU) > _CURVE_LRU_MAXSIZE:
        _CURVE_LRU.popitem(last=False)


def f_clim_cache_size_bytes(cache_dir: Path | None = None) -> int:
    """Devuelve el tamaño total en bytes de la caché de F_clim en disco."""
    base = Path(cache_dir or get_settings().cache_dir) / "f_clim"
    if not base.exists():
        return 0
    return sum(p.stat().st_size for p in base.rglob("*.json") if p.is_file())
