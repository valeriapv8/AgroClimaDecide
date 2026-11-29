"""Configuración central de la aplicación y carga de archivos YAML."""

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
DATA_DIR = BASE_DIR / "data"


class Settings(BaseSettings):
    """Variables de entorno y configuración base de AgroClima Decide."""

    anthropic_api_key: str = ""
    claude_model: str = "claude-sonnet-5-5"
    telegram_bot_token: str = ""
    default_zone: str = "san_julian"
    default_lang: str = "es"
    database_url: str = f"sqlite:///{(DATA_DIR / 'agroclima.db').as_posix()}"
    cache_dir: str = str(DATA_DIR / "cache")
    offline_mode: bool = False
    prewarm: bool = False
    owner_ref_salt: str = "agroclima-dev-salt"
    map_provider_key: str = ""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Devuelve la instancia única de configuración."""
    return Settings()


def _load_yaml(filename: str) -> dict[str, Any]:
    path = CONFIG_DIR / filename
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@lru_cache
def load_zones_config() -> dict[str, Any]:
    """Carga la configuración de zonas desde config/zones.yaml."""
    return _load_yaml("zones.yaml")


@lru_cache
def load_agronomy_config() -> dict[str, Any]:
    """Carga los parámetros agronómicos desde config/agronomy.yaml."""
    return _load_yaml("agronomy.yaml")


@lru_cache
def load_map_config() -> dict[str, Any]:
    """Carga la configuración de mapas desde config/map.yaml."""
    return _load_yaml("map.yaml")
