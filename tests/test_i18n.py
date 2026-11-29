"""Pruebas unitarias de i18n (es/en) y validación del parámetro lang."""

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_explain, get_lang
from app.i18n import get_labels


def _collect_keys(d: dict, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for k, v in d.items():
        full = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            keys.update(_collect_keys(v, full))
        else:
            keys.add(full)
    return keys


def test_es_and_en_have_identical_keys():
    es = get_labels("es")
    en = get_labels("en")
    assert _collect_keys(es) == _collect_keys(en)


def test_invalid_lang_returns_422():
    dummy = FastAPI()

    @dummy.get("/probe")
    def _probe(lang: str = Depends(get_lang), explain: bool = Depends(get_explain)):
        return {"lang": lang, "explain": explain}

    client = TestClient(dummy)
    assert client.get("/probe?lang=es").status_code == 200
    assert client.get("/probe?lang=en").status_code == 200
    r_bad = client.get("/probe?lang=xx")
    assert r_bad.status_code == 422
    assert "es" in r_bad.json()["detail"] and "en" in r_bad.json()["detail"]
