"""Servidor de desenvolupament: l'API de Bouba + el frontend + un inici de sessió sense Supabase.

NO és per a producció. A producció el token el dona Supabase Auth i el frontend es publica a part.

Arrencar des de la carpeta backend/:
    uvicorn scripts.servidor_dev:app --reload
    → http://localhost:8000          (maqueta connectada)
    → http://localhost:8000/docs     (API)

Què afegeix (sense tocar el codi de app/):
- POST /v1/dev/token {"login": "nvalls"} → token HS256 signat amb SUPABASE_JWT_SECRET del .env,
  per a un usuari que ja existeix a auth.users. Només funciona si hi ha secret.
- Serveix la carpeta ../frontend a l'arrel.
"""
import time
from pathlib import Path

import jwt
import psycopg
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import config
from app.main import app

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


class PeticioToken(BaseModel):
    login: str


def _error(status: int, codigo: str, ca: str, es: str):
    return JSONResponse({"codigo": codigo, "missatge": ca, "mensaje": es}, status_code=status)


@app.post("/v1/dev/token", include_in_schema=False)
def token_dev(p: PeticioToken):
    c = config()
    if not c.supabase_jwt_secret:
        return _error(503, "SIN_SECRETO", "Falta SUPABASE_JWT_SECRET al .env del backend.",
                      "Falta SUPABASE_JWT_SECRET en el .env del backend.")
    login = p.login.strip().lower()
    email = login if "@" in login else f"{login}@cat.example"
    with psycopg.connect(c.database_url, autocommit=True) as cx:
        fila = cx.execute("select id::text from auth.users where lower(email) = %s", (email,)).fetchone()
        if not fila:
            return _error(404, "NO_ENCONTRADO", "Aquest usuari no existeix.", "Este usuario no existe.")
        cx.execute("update auth.users set last_sign_in_at = now() where id = %s", (fila[0],))
    token = jwt.encode({"sub": fila[0], "aud": c.jwt_audience, "email": email, "exp": int(time.time()) + 8 * 3600},
                       c.supabase_jwt_secret, algorithm="HS256")
    return {"access_token": token, "token_type": "bearer"}


# La ruta «/v1 desconocida» de app/main.py tiene que ir después de /v1/dev/token.
app.router.routes.sort(key=lambda r: getattr(r, "path", "") == "/v1/{resto:path}")

if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
