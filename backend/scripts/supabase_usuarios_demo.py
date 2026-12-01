"""Usuarios de demo y datos sintéticos en un proyecto de Supabase real (pasos 4 del montaje).

El seed.sql mete los usuarios directamente en auth.users, sin contraseña, y así no podrían
iniciar sesión. Este script:

  1. Los crea con la API de administración de Auth, con los MISMOS ids que el seed
     (los roles y los datos de demo van ligados a esos ids). Pide las contraseñas.
  2. Con --seed, aplica el seed sin sus líneas de auth.users (roles, consorciados, suministro…).

Siempre DESPUÉS de las migraciones (supabase db push): así el trigger B3 crea cat.usuario
con su departamento.

    cd backend
    export SUPABASE_URL=https://REF.supabase.co
    export SUPABASE_SERVICE_ROLE_KEY=...     # Settings → API Keys → Legacy → service_role
    export DATABASE_URL=postgresql://...     # Session pooler, puerto 5432 (solo para --seed)
    python scripts/supabase_usuarios_demo.py --seed

También lee esas variables del .env. Las contraseñas no se guardan en ningún sitio.
"""
import argparse
import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
SEED = BACKEND / "supabase" / "seed.sql"
LINEA_AUTH = re.compile(
    r"insert into auth\.users \(id, email, raw_user_meta_data\) values \('([^']+)', '([^']+)', '(.+)'::jsonb\);"
)


def leer_env():
    """Variables del entorno; si faltan, del .env de backend/."""
    env = {}
    f = BACKEND / ".env"
    if f.exists():
        for linea in f.read_text(encoding="utf-8").splitlines():
            if "=" in linea and not linea.lstrip().startswith("#"):
                k, v = linea.split("=", 1)
                env[k.strip()] = v.strip()
    env.update({k: v for k, v in os.environ.items() if v})
    return env


def usuarios_del_seed():
    usuarios = []
    for linea in SEED.read_text(encoding="utf-8").splitlines():
        m = LINEA_AUTH.match(linea.strip())
        if m:
            uid, email, meta = m.groups()
            meta = json.loads(meta.replace("''", "'"))
            meta.setdefault("idioma", "ca")
            usuarios.append((uid, email, meta))
    if not usuarios:
        sys.exit(f"No he encontrado usuarios de demo en {SEED}")
    return usuarios


def alta(url, clave, uid, email, meta, contrasena):
    cuerpo = json.dumps({"id": uid, "email": email, "password": contrasena,
                         "email_confirm": True, "user_metadata": meta}).encode()
    req = urllib.request.Request(
        url.rstrip("/") + "/auth/v1/admin/users", data=cuerpo, method="POST",
        headers={"apikey": clave, "Authorization": f"Bearer {clave}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def aplicar_seed(database_url):
    import psycopg

    sql = "\n".join(l for l in SEED.read_text(encoding="utf-8").splitlines()
                    if "insert into auth.users" not in l)
    with psycopg.connect(database_url) as c:
        c.execute(sql)
    print("· Seed aplicado (sin auth.users)")


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--seed", action="store_true", help="aplicar también el seed sin auth.users")
    p.add_argument("--misma", action="store_true", help="pedir una sola contraseña para los 5 usuarios")
    args = p.parse_args()

    env = leer_env()
    url, clave = env.get("SUPABASE_URL"), env.get("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not clave:
        sys.exit("Faltan SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY (entorno o .env).")
    if args.seed and not env.get("DATABASE_URL"):
        sys.exit("Para --seed hace falta DATABASE_URL (Session pooler, puerto 5432).")

    usuarios = usuarios_del_seed()
    comun = getpass.getpass("Contraseña para todos: ") if args.misma else None
    errores = 0
    for uid, email, meta in usuarios:
        contrasena = comun or getpass.getpass(f"Contraseña para {email}: ")
        estado, texto = alta(url, clave, uid, email, meta, contrasena)
        if estado in (200, 201):
            print(f"· {email}: creado")
        elif estado == 422 and ("already" in texto or "exists" in texto):
            print(f"· {email}: ya existía, no se toca")
        else:
            errores += 1
            print(f"· {email}: ERROR {estado} {texto[:200]}")
            if estado == 401:
                print("  (401: usa la clave service_role de Settings → API Keys → Legacy)")
    if errores:
        sys.exit(f"{errores} usuario(s) con error; no aplico el seed.")
    if args.seed:
        aplicar_seed(env["DATABASE_URL"])


if __name__ == "__main__":
    main()
