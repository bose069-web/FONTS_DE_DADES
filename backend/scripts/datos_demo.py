"""Dades de DEMO per provar la maqueta connectada a l'API. Tot és sintètic.

Fa servir la mateixa API (no escriu a les taules de lots o enviaments a mà), com ho faria la maqueta:
- Núria Valls crea quatre informes de Subministrament (juliol a octubre de 2026) i els exporta.
- Lots amb Carles Mas de revisor: dos ja enviats, un revisat amb arxius per enviar i un en revisió.
- Jordi Puig té un lot en revisió.

L'únic que s'escriu directament a la BD són els vectors (taules `fragmento` i `departamento_perfil`):
a l'aplicació real els posa l'ETL d'Izan amb Ollama. Aquí són vectors sintètics de 1024 dimensions,
perquè el servei de departament proposat de Bouba tingui alguna cosa a comparar.

    cd backend && python3 scripts/datos_demo.py          (no fa res si ja hi ha lots)
    cd backend && python3 scripts/datos_demo.py --forca  (els afegeix igualment)
"""
import math
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import jwt  # noqa: E402
import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import config  # noqa: E402
from app.main import app  # noqa: E402

C = config()
DIM = 1024
rnd = random.Random(27)


def sql(q, args=None):
    with psycopg.connect(C.database_url, autocommit=True) as cx:
        cur = cx.execute(q, args)
        return cur.fetchall() if cur.description else None


def uid(login):
    return sql("select id::text from auth.users where email = %s", (f"{login}@cat.example",))[0][0]


class Com:
    """Crida l'API com un usuari, amb un token signat amb el secret del .env."""

    def __init__(self, cli, login):
        tok = jwt.encode({"sub": uid(login), "aud": C.jwt_audience, "exp": int(time.time()) + 3600},
                         C.supabase_jwt_secret, algorithm="HS256")
        self.cli, self.h, self.login = cli, {"Authorization": f"Bearer {tok}"}, login

    def __call__(self, metode, ruta, json=None, ok=(200, 201, 204)):
        r = self.cli.request(metode, "/v1" + ruta, headers=self.h, json=json)
        if r.status_code not in ok:
            raise SystemExit(f"{self.login} {metode} {ruta} → {r.status_code} {r.text}")
        return r.json() if r.content else None


def unit(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def lit(v):
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def main():
    if not C.supabase_jwt_secret:
        raise SystemExit("Falta SUPABASE_JWT_SECRET al .env (mira .env.dev).")
    if sql("select count(*) from cat.lote_revision")[0][0] and "--forca" not in sys.argv:
        print("  Ja hi ha lots: no hi afegeixo res (fes servir --forca per afegir-los igualment).")
        return

    deps = {codi: i for i, codi in sql("select id, codigo from cat.departamento")}
    dest = {nom: i for i, nom in sql("select id, nombre from cat.destinatario")}
    sub = sql("select id from cat.plantilla_informe where codigo = 'subministrament'")[0][0]

    # Perfils de departament: cada departament té una «direcció» pròpia.
    base = {d: unit([rnd.gauss(0, 1) for _ in range(DIM)]) for d in deps.values()}
    for d, v in base.items():
        sql("""insert into cat.departamento_perfil (departamento_id, embedding, modelo_embedding, n_muestras)
               values (%s, %s::vector, %s, 12) on conflict (departamento_id) do nothing""", (d, lit(v), C.modelo_embedding))

    def vector(arxiu, dep, altre=None, pes=1.0):
        v = base[deps[dep]] if altre is None else [pes * a + (1 - pes) * b for a, b in zip(base[deps[dep]], base[deps[altre]])]
        v = unit([x + rnd.gauss(0, 0.012) for x in v])
        sql("""insert into cat.fragmento (archivo_id, orden, tipo, texto, embedding, modelo_embedding)
               values (%s, 1, 'cuerpo', 'Informe de subministrament', %s::vector, %s)""", (arxiu, lit(v), C.modelo_embedding))

    with TestClient(app) as cli:
        nuria, carles, jordi = Com(cli, "nvalls"), Com(cli, "cmas"), Com(cli, "jpuig")

        def informe(qui, mes, fi):
            return qui("POST", "/informes", {"plantilla_id": sub, "parametros": {
                "periodo_inicio": f"2026-{mes:02d}-01", "periodo_fin": f"2026-{mes:02d}-{fi}"}})["id"]

        def exporta(qui, inf, fmt="pdf"):
            return qui("POST", f"/informes/{inf}/exportaciones", {"formato": fmt})["archivo_id"]

        def lot(qui, arxius, revisor, msg):
            return qui("POST", "/lotes", {"archivos_ids": arxius, "revisor_id": uid(revisor), "mensaje": msg})["id"]

        def decideix(l, a, d, comentari=None):
            carles("PUT", f"/lotes/{l}/archivos/{a}/decision", {"decision": d, "comentario": comentari})

        # Juliol i agost: revisats, departament confirmat i enviats.
        jul = exporta(nuria, informe(nuria, 7, 31)); vector(jul, "explotacio")
        l1 = lot(nuria, [jul], "cmas", "Subministrament de juliol per revisar.")
        decideix(l1, jul, "aprobado")
        nuria("POST", f"/archivos/{jul}/departamento-propuesto/confirmar", {})
        nuria("POST", "/envios", {"lote_id": l1, "archivos_ids": [jul],
                                  "destinatarios_ids": [dest["Direcció del CAT"], dest["Consorciats"]]})

        ago = exporta(nuria, informe(nuria, 8, 31)); vector(ago, "explotacio", "direccio", 0.55)
        l2 = lot(nuria, [ago], "cmas", "Agost, amb la nova agrupació per comarca.")
        decideix(l2, ago, "aprobado")
        nuria("POST", f"/archivos/{ago}/departamento-propuesto/confirmar", {"departamento_id": deps["explotacio"]})
        nuria("POST", "/envios", {"lote_id": l2, "archivos_ids": [ago], "destinatarios_ids": [dest["Direcció del CAT"]]})

        # Setembre: tres formats. Dos aprovats (queden «Per enviar») i un retornat.
        inf9 = informe(nuria, 9, 30)
        s_pdf, s_doc, s_xls = exporta(nuria, inf9, "pdf"), exporta(nuria, inf9, "docx"), exporta(nuria, inf9, "xlsx")
        vector(s_pdf, "explotacio")
        vector(s_doc, "explotacio", "qualitat", 0.5)   # coincidència baixa: també podria ser Qualitat
        vector(s_xls, "explotacio")
        l3 = lot(nuria, [s_pdf, s_doc, s_xls], "cmas", "Setembre en PDF, Word i Excel.")
        decideix(l3, s_pdf, "aprobado")
        decideix(l3, s_doc, "aprobado")
        decideix(l3, s_xls, "retornado", "A l'Excel falta la columna del total per comarca. Afegeix-la i torna-me'l.")

        # Octubre: en revisió.
        oct_ = exporta(nuria, informe(nuria, 10, 31)); vector(oct_, "explotacio")
        lot(nuria, [oct_], "cmas", "Octubre: és el primer mes amb les dades del nou punt d'entrega.")

        # Jordi també té un lot en revisió.
        j = exporta(jordi, informe(jordi, 10, 31), "xlsx"); vector(j, "explotacio", "qualitat", 0.8)
        lot(jordi, [j], "cmas", "Carles, et passo l'Excel d'octubre.")

    n = sql("select (select count(*) from cat.lote_revision), (select count(*) from cat.archivo), (select count(distinct codigo) from cat.envio)")[0]
    print(f"  {n[0]} lots, {n[1]} arxius i {n[2]} enviaments de demo.")


if __name__ == "__main__":
    main()
