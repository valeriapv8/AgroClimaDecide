"""Dependencias comunes de FastAPI (lang, explain)."""

from fastapi import HTTPException, Query

from app.i18n import SUPPORTED_LANGS


def get_lang(lang: str = Query(default="es", description="Idioma de etiquetas: es | en")) -> str:
    """Valida el parámetro `lang` y devuelve 422 si no es `es` o `en`."""
    if lang not in SUPPORTED_LANGS:
        raise HTTPException(
            status_code=422,
            detail=f"Valor inválido para 'lang': '{lang}'. Debe ser 'es' o 'en'.",
        )
    return lang


def get_explain(
    explain: bool = Query(default=False, description="Si es true, solicita explicación de IA"),
) -> bool:
    """Parámetro booleano `explain` para comparar sin IA vs con IA."""
    return explain
