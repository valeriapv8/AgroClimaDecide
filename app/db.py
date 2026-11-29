"""Configuración de base de datos SQLite con SQLAlchemy 2."""

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.settings import get_settings


class Base(DeclarativeBase):
    """Clase base para modelos ORM."""


def _build_engine():
    settings = get_settings()
    db_url = settings.database_url
    connect_args = {}
    if db_url.startswith("sqlite:///"):
        raw_path = db_url.replace("sqlite:///", "", 1)
        if raw_path != ":memory:":
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
        connect_args = {"check_same_thread": False}
    return create_engine(db_url, connect_args=connect_args, future=True)


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db() -> None:
    """Crea las tablas registradas si aún no existen."""
    # Importar modelos para registrar metadatos antes de create_all
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Dependencia FastAPI que entrega una sesión de BD por solicitud."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
