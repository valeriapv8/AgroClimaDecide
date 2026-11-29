"""Esquemas Pydantic compartidos."""

from typing import Literal

from pydantic import BaseModel

RiskLevel = Literal["green", "yellow", "red"]
DataOrigin = Literal["real", "simulated", "assumption"]


class HealthResponse(BaseModel):
    """Respuesta del endpoint de salud del servicio."""

    status: str
    app: str
    default_zone: str
    default_lang: str
    offline_mode: bool
    ai_configured: bool
    database_ok: bool
