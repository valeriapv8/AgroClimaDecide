"""Interfaz base y contratos para proveedores climáticos diarios."""

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from typing import Literal

import numpy as np
import pandas as pd

DAILY_COLUMNS = [
    "date",
    "rain_mm",
    "t_max_c",
    "t_min_c",
    "et0_mm",
    "soil_wetness_root",
]

ServedFrom = Literal["api", "cache", "fixture"]


class ClimateServiceError(RuntimeError):
    """Error claro en español al consultar o leer datos climáticos."""


@dataclass(frozen=True)
class ClimateMetadata:
    """Metadatos obligatorios de trazabilidad en cada consulta climática."""

    provider: str
    data_origin: Literal["real"] = "real"
    served_from: ServedFrom = "api"
    fetched_at: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def utc_now_iso() -> str:
    """Devuelve la marca temporal UTC en formato ISO 8601."""
    return datetime.now(timezone.utc).isoformat()


def normalize_daily_dataframe(
    df: pd.DataFrame,
    metadata: ClimateMetadata,
) -> pd.DataFrame:
    """Asegura el esquema fijo de columnas, tipos y metadatos en attrs."""
    out = pd.DataFrame(index=df.index)
    out["date"] = pd.to_datetime(df["date"]).dt.date

    for col in ("rain_mm", "t_max_c", "t_min_c", "et0_mm", "soil_wetness_root"):
        if col in df.columns:
            out[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
        else:
            out[col] = pd.Series(np.nan, index=df.index, dtype="float64")

    out = out[DAILY_COLUMNS].sort_values("date").drop_duplicates(subset=["date"]).reset_index(drop=True)
    meta_dict = metadata.to_dict()
    out.attrs.update(meta_dict)
    out.attrs["metadata"] = meta_dict
    return out


class ClimateProvider(ABC):
    """Interfaz común para proveedores de clima diario."""

    provider_name: str

    @abstractmethod
    async def get_daily(
        self,
        lat: float,
        lon: float,
        start: date,
        end: date,
    ) -> pd.DataFrame:
        """Obtiene series diarias normalizadas con columnas fijas y metadatos."""
