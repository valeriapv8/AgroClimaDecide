"""Endpoint de verificación de estado (/health)."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import HealthResponse
from app.settings import get_settings

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Comprueba que la API y la base de datos SQLite respondan correctamente."""
    settings = get_settings()
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app="agroclima-decide",
        default_zone=settings.default_zone,
        default_lang=settings.default_lang,
        offline_mode=settings.offline_mode,
        ai_configured=bool(settings.anthropic_api_key.strip()),
        database_ok=db_ok,
    )
