"""Balance hídrico diario de cubeta con coeficiente de estrés FAO-56."""

from datetime import date, timedelta

import numpy as np
import pandas as pd

from app.services.engine.params import AgronomyConfig, load_agronomy_params
from app.services.engine.phenology import stage_for

WATER_BALANCE_COLUMNS = [
    "date",
    "stage",
    "kc",
    "ky",
    "et0",
    "etc",
    "rain",
    "storage_mm",
    "eta",
    "ks",
    "stress",
    "drainage_mm",
]


def run_water_balance(
    climate_df: pd.DataFrame,
    sowing_date: date,
    cycle_days: int | None = None,
    awc_mm: float | None = None,
    initial_moisture_fraction: float | None = None,
    cfg: AgronomyConfig | None = None,
    end_date: date | None = None,
) -> pd.DataFrame:
    """Ejecuta el balance hídrico diario desde sowing_date hasta fin de ciclo o end_date."""
    params = cfg or load_agronomy_params()
    cycle = cycle_days if cycle_days is not None else params.crop.default_cycle_days
    taw = float(awc_mm if awc_mm is not None else params.soil.available_water_capacity_mm)
    init_frac = float(
        initial_moisture_fraction
        if initial_moisture_fraction is not None
        else params.soil.initial_moisture_fraction
    )
    p = float(params.water_model.depletion_fraction_p)

    if taw <= 0:
        raise ValueError(f"awc_mm (TAW) debe ser > 0 (recibido: {taw}).")
    if not (0.0 <= init_frac <= 1.0):
        raise ValueError(f"initial_moisture_fraction debe estar en [0, 1] (recibido: {init_frac}).")

    harvest_date = sowing_date + timedelta(days=cycle)
    target_end = min(harvest_date, end_date) if end_date is not None else harvest_date
    if target_end < sowing_date:
        raise ValueError(f"La fecha final ({target_end}) es anterior a la siembra ({sowing_date}).")

    df = climate_df.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.date
    window_df = (
        df[(df["date"] >= sowing_date) & (df["date"] <= target_end)]
        .sort_values("date")
        .drop_duplicates(subset=["date"])
        .reset_index(drop=True)
    )

    expected_days = (target_end - sowing_date).days + 1
    if len(window_df) != expected_days:
        raise ValueError(
            f"Faltan días climáticos en el rango [{sowing_date}, {target_end}]: "
            f"se esperaban {expected_days} días y hay {len(window_df)}."
        )

    if window_df["rain_mm"].isna().any() or window_df["et0_mm"].isna().any():
        bad_dates = window_df.loc[
            window_df["rain_mm"].isna() | window_df["et0_mm"].isna(), "date"
        ].tolist()
        raise ValueError(
            f"Datos climáticos faltantes (NaN en rain_mm o et0_mm) dentro del ciclo en fechas: "
            f"{bad_dates[:5]}"
        )

    raw_threshold = (1.0 - p) * taw
    storage = init_frac * taw
    rows: list[dict] = []

    for row in window_df.itertuples(index=False):
        cur_date: date = row.date
        rain = float(row.rain_mm)
        et0 = max(0.0, float(row.et0_mm))

        st = stage_for(sowing_date, cycle, cur_date, params)
        etc = st.kc * et0
        ks = min(1.0, storage / raw_threshold) if raw_threshold > 0 else 1.0
        raw_eta = ks * etc
        # Limitar ETa al agua disponible para conservar masa exacta sin almacenamiento negativo
        eta = min(raw_eta, max(0.0, storage + rain))
        unclipped = storage + rain - eta
        drainage = max(0.0, unclipped - taw)
        storage = unclipped - drainage
        stress = 1.0 - (eta / etc) if etc > 0 else 0.0

        rows.append(
            {
                "date": cur_date,
                "stage": st.stage_id,
                "kc": st.kc,
                "ky": st.ky,
                "et0": et0,
                "etc": etc,
                "rain": rain,
                "storage_mm": storage,
                "eta": eta,
                "ks": ks,
                "stress": stress,
                "drainage_mm": drainage,
            }
        )

    return pd.DataFrame(rows, columns=WATER_BALANCE_COLUMNS)
