"""Utilidades de internacionalización (es/en) para etiquetas y respuestas."""

import json
from functools import lru_cache
from pathlib import Path

SUPPORTED_LANGS = ("es", "en")
_I18N_DIR = Path(__file__).resolve().parent


@lru_cache
def get_labels(lang: str = "es") -> dict:
    """Devuelve el diccionario de etiquetas para `es` o `en`."""
    if lang not in SUPPORTED_LANGS:
        raise ValueError(f"Idioma no soportado: '{lang}'. Valores permitidos: {SUPPORTED_LANGS}.")
    path = _I18N_DIR / f"{lang}.json"
    return json.loads(path.read_text(encoding="utf-8"))
