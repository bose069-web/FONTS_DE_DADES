"""Font de Dades · API (backend de Boubacar Seck).

Arrancar:  uvicorn app.main:app --reload
Documentación: /docs (generada) · contrato acordado: openapi.yaml
"""
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from .db import cerrar_pool
from .errores import ErrorApi, manejar_db, manejar_error_api, manejar_validacion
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

for m in (catalogos, informes, archivos, lotes):
    app.include_router(m.r, prefix="/v1")


@app.get("/salud", include_in_schema=False)
def salud():
    return {"ok": True}
