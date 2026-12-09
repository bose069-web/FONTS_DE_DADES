"""Font de Dades · API (backend de Boubacar Seck).

Arrancar:  uvicorn app.main:app --reload
Documentación: /docs (generada) · contrato acordado: openapi.yaml
"""
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from .db import cerrar_pool
from .errores import ErrorApi, manejar_db, manejar_error_api, manejar_http, manejar_inesperado, manejar_validacion
from .rutas import archivos, catalogos, informes, lotes


@asynccontextmanager
async def vida(_: FastAPI):
    yield
    cerrar_pool()


app = FastAPI(title="Font de Dades · API", version="0.2.0", root_path="", lifespan=vida)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.add_exception_handler(ErrorApi, manejar_error_api)
app.add_exception_handler(RequestValidationError, manejar_validacion)
app.add_exception_handler(psycopg.Error, manejar_db)
app.add_exception_handler(Exception, manejar_inesperado)
app.add_exception_handler(StarletteHTTPException, manejar_http)

for m in (catalogos, informes, archivos, lotes):
    app.include_router(m.r, prefix="/v1")


def registrar_v1_desconocida(aplicacion: FastAPI):
    """Cualquier /v1/... que no sea una ruta de la API responde 404 en JSON.
    Así no cae en el servidor de la web (servidor_dev.py), que reventaba con nombres raros
    (monkey test, fallos 3 y 4). Se llama DESPUÉS de registrar todas las rutas /v1."""
    @aplicacion.api_route("/v1/{resto:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    def v1_desconocida(resto: str):
        raise ErrorApi("NO_ENCONTRADO")


registrar_v1_desconocida(app)


@app.get("/salud", include_in_schema=False)
def salud():
    return {"ok": True}
