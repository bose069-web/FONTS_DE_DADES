"""Snapshots de regresión: guardan cómo responde hoy el backend y avisan si algo cambia sin querer.

Cada snapshot es un JSON en tests/regresion/__snapshots__/. Si un cambio es a propósito:

    ACTUALIZAR_SNAPSHOTS=1 python -m pytest tests/regresion

y se revisa el diff de los .json en el commit (así el equipo ve qué ha cambiado en la API).

Antes de comparar se quitan los valores que cambian en cada ejecución: fechas y horas de creación,
el año de los códigos (L-2026-001 → L-AAAA-001), tokens, hashes y tamaños de los ficheros exportados.
"""
import json
import os
import re
from pathlib import Path

import pytest

DIR = Path(__file__).resolve().parent / "__snapshots__"
ACTUALIZAR = os.environ.get("ACTUALIZAR_SNAPSHOTS") == "1"

_FECHA_HORA = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?([+-]\d{2}:?\d{2}|Z)?$")
_CODIGO = re.compile(r"\b([LE])-20\d\d-(\d{3})\b")
_VOLATILES = {"tamano_bytes", "hash", "access_token", "ultimo_acceso", "last_sign_in_at", "duracion_ms"}


def normalizar(v, clave: str | None = None):
    if clave in _VOLATILES:
        return "<variable>"
    if isinstance(v, dict):
        return {k: normalizar(v[k], k) for k in sorted(v)}
    if isinstance(v, (list, tuple)):
        return [normalizar(x) for x in v]
    if isinstance(v, str):
        if _FECHA_HORA.match(v):
            return "<fecha-hora>"
        return _CODIGO.sub(r"\1-AAAA-\2", v)
    if isinstance(v, float) and v.is_integer():
        return int(v) if abs(v) < 2**53 else v
    return v


def comprobar(nombre: str, valor, directorio: Path = DIR):
    """Compara `valor` con el snapshot `nombre`. Si no existe (o ACTUALIZAR_SNAPSHOTS=1), lo escribe."""
    actual = normalizar(valor)
    f = Path(directorio) / f"{nombre}.json"
    texto = json.dumps(actual, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if ACTUALIZAR or not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(texto, encoding="utf-8")
        if not ACTUALIZAR:
            pytest.fail(f"Snapshot nuevo {f.name}: revísalo y vuelve a lanzar los tests.")
        return
    guardado = json.loads(f.read_text(encoding="utf-8"))
    # Comparamos el JSON ya serializado para que int/float y tuplas/listas cuenten igual
    assert json.loads(texto) == guardado, (
        f"La respuesta ha cambiado respecto al snapshot {f.name}. "
        "Si el cambio es a propósito: ACTUALIZAR_SNAPSHOTS=1 python -m pytest …"
    )
