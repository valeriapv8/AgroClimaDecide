"""Aproximación de ET0 diaria mediante Hargreaves-Samani (FAO-56 Ec. 50).

Se usa únicamente como aproximación de respaldo en análisis de sensibilidad cuando
un proveedor (como NASA POWER) no entrega ET0 Penman-Monteith directamente.
"""

import math
from datetime import date

import numpy as np
import pandas as pd

_GSC = 0.0820  # Constante solar MJ m^-2 min^-1
_LATENT_HEAT = 2.45  # MJ kg^-1 (para convertir MJ m^-2 día^-1 a mm/día)


def extraterrestrial_radiation_mm(lat_deg: float, on_date: date) -> float:
    """Calcula la radiación extraterrestre diaria Ra en equivalente mm/día (FAO-56 Ec. 21)."""
    j = on_date.timetuple().tm_yday
    phi = math.radians(lat_deg)
    dr = 1.0 + 0.033 * math.cos(2.0 * math.pi * j / 365.0)
    delta = 0.409 * math.sin(2.0 * math.pi * j / 365.0 - 1.39)
    arg = max(-1.0, min(1.0, -math.tan(phi) * math.tan(delta)))
    ws = math.acos(arg)
    ra_mj = (
        (24.0 * 60.0 / math.pi)
        * _GSC
        * dr
        * (
            ws * math.sin(phi) * math.sin(delta)
            + math.cos(phi) * math.cos(delta) * math.sin(ws)
        )
    )
    return max(0.0, ra_mj / _LATENT_HEAT)


def hargreaves_et0_mm(
    lat_deg: float,
    on_date: date,
    t_max_c: float,
    t_min_c: float,
) -> float:
    """Estima ET0 diaria (mm/día) por Hargreaves a partir de Tmax, Tmin y latitud."""
    if np.isnan(t_max_c) or np.isnan(t_min_c):
        return float("nan")
    tdiff = max(0.0, float(t_max_c) - float(t_min_c))
    tmean = 0.5 * (float(t_max_c) + float(t_min_c))
    ra_mm = extraterrestrial_radiation_mm(lat_deg, on_date)
    et0 = 0.0023 * (tmean + 17.8) * math.sqrt(tdiff) * ra_mm
    return max(0.0, float(et0))


def fill_et0_with_hargreaves(df: pd.DataFrame, lat_deg: float) -> pd.DataFrame:
    """Devuelve una copia del DataFrame con et0_mm calculada por Hargreaves."""
    out = df.copy()
    dates = pd.to_datetime(out["date"]).dt.date
    out["et0_mm"] = [
        hargreaves_et0_mm(lat_deg, d, tmax, tmin)
        for d, tmax, tmin in zip(dates, out["t_max_c"], out["t_min_c"])
    ]
    return out
