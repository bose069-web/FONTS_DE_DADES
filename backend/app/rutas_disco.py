"""Rutas de disco seguras: todo lo que la API lee o escribe queda dentro de ALMACEN_DIR.

Una carpeta (`carpeta.ruta`, `usuario.ruta_archivador`) es una ruta VIRTUAL como `/arxiu/nvalls`,
relativa a ALMACEN_DIR. No se aceptan `..`, barras invertidas, unidades (`C:`) ni rutas de red
(`\\\\srv\\...`): así nadie puede hacer que la API escriba fuera del almacén (monkey test, fallo 8).
Si el archivo real está en una carpeta de red, se apunta ALMACEN_DIR a esa carpeta.
"""
import re
from pathlib import Path

from .config import config
from .errores import ErrorApi

_SEGMENTO = re.compile(r"^[\w .\-()]+$", re.UNICODE)
MAX_RUTA = 200


def normalizar_carpeta(texto: str, campo: str = "ruta") -> str:
    """Valida y deja la ruta como `/a/b`. Lanza VALIDACION si no vale."""
    malo = ErrorApi("VALIDACION", {campo: "La carpeta ha de ser una ruta dins de l'arxiu, com /arxiu/informes."})
    if not texto or "\x00" in texto or "\\" in texto or ":" in texto or len(texto) > MAX_RUTA:
        raise malo
    partes = [p.strip() for p in texto.strip().split("/") if p.strip()]
    if not partes:
        raise malo
    for p in partes:
        if p in (".", "..") or not _SEGMENTO.match(p):
            raise malo
    return "/" + "/".join(partes)


def en_almacen(ruta: str) -> Path | None:
    """Ruta real dentro de ALMACEN_DIR, o None si la ruta guardada sale de él."""
    if not ruta or "\x00" in ruta or "\\" in ruta or ":" in ruta:
        return None
    raiz = config().almacen_dir.resolve()
    destino = (raiz / ruta.lstrip("/")).resolve()
    try:
        destino.relative_to(raiz)
    except ValueError:
        return None
    return destino


def en_almacen_o_error(ruta: str, campo: str = "carpeta_id") -> Path:
    p = en_almacen(ruta)
    if p is None:
        raise ErrorApi("VALIDACION", {campo: "Aquesta carpeta no és dins de l'arxiu del servidor. Tria'n una altra."})
    return p
