"""R5 · Matriz de permisos: qué puede hacer cada usuario de demo (código HTTP que responde la API).

Núria (nvalls) redactora · Carles (cmas) revisor · Laia (lsoler) admin · Jordi (jpuig) redactor+revisor ·
Anna (aroig) redactora. El lote de partida es de Núria con Carles de revisor (fixture `lote`).
404 = la RLS no le deja ver el lote o el informe (no se revela que existe).
Si cambia una casilla, o es un fallo o es una decisión nueva: entonces se actualiza la tabla.
"""
import pytest

from conftest import OCTUBRE, USUARIOS, sub

QUIEN = ["nvalls", "cmas", "lsoler", "jpuig", "aroig"]


def _acciones(lote):
    L, a0, a1, inf = lote["id"], lote["archivos"][0], lote["archivos"][1], lote["informe_id"]
    return {
        "ver usuarios": ("get", "/usuarios", None),
        "invitar usuario": ("post", "/usuarios", {"nombre": "Nova Persona", "email": "nova@cat.example", "roles": ["redactor"]}),
        "cambiar roles": ("patch", f"/usuarios/{USUARIOS['aroig']}", {"roles": ["redactor", "revisor"]}),
        "alta destinatario": ("post", "/destinatarios", {"nombre": "Prova", "tipo": "otro", "email": "prova@cat.example"}),
        "baja destinatario": ("delete", "/destinatarios/1", None),
        "crear informe": ("post", "/informes", {"plantilla_id": sub(), "parametros": dict(OCTUBRE)}),
        "ver informe ajeno": ("get", f"/informes/{inf}", None),
        "exportar informe": ("post", f"/informes/{inf}/exportaciones", {"formato": "pdf"}),
        "crear lote con archivos de Núria": ("post", "/lotes", {"archivos_ids": [a0], "revisor_id": USUARIOS["cmas"]}),
        "ver lote": ("get", f"/lotes/{L}", None),
        "aprobar": ("put", f"/lotes/{L}/archivos/{a0}/decision", {"decision": "aprobado"}),
        "retornar": ("put", f"/lotes/{L}/archivos/{a1}/decision", {"decision": "retornado", "comentario": "Revisa-ho"}),
        "anular lote": ("post", f"/lotes/{L}/anular", None),
        "departamentos del lote": ("get", f"/lotes/{L}/departamentos-propuestos", None),
        "reprocesar vectores": ("post", "/vectorizacion/reprocesar", {}),
        "actividad": ("get", "/actividad", None),
        "ver envíos": ("get", "/envios", None),
    }


# Código HTTP por usuario, en el orden de QUIEN
ESPERADO = {
    "ver usuarios":                     [200, 200, 200, 200, 200],
    "invitar usuario":                  [403, 403, 503, 403, 403],  # admin: 503 sin Supabase (invita por Auth)
    "cambiar roles":                    [403, 403, 200, 403, 403],
    "alta destinatario":                [403, 403, 201, 403, 403],
    "baja destinatario":                [403, 403, 204, 403, 403],
    "crear informe":                    [201, 403, 403, 201, 201],
    "ver informe ajeno":                [200, 200, 200, 404, 404],
    "exportar informe":                 [201, 403, 403, 404, 404],
    "crear lote con archivos de Núria": [409, 403, 403, 404, 404],  # Núria: ya está en su lote
    "ver lote":                         [200, 200, 200, 404, 404],
    "aprobar":                          [403, 200, 403, 404, 403],
    "retornar":                         [403, 200, 403, 404, 403],
    "anular lote":                      [200, 403, 200, 404, 404],  # el admin también puede anular
    "departamentos del lote":           [200, 200, 200, 404, 404],  # revisor y admin: lista vacía
    "reprocesar vectores":              [403, 403, 202, 403, 403],
    "actividad":                        [200, 200, 200, 200, 200],
    "ver envíos":                       [200, 200, 200, 200, 200],
}


@pytest.mark.parametrize("quien", QUIEN)
@pytest.mark.parametrize("accion", sorted(ESPERADO))
def test_permiso(api, lote, accion, quien):
    metodo, ruta, body = _acciones(lote)[accion]
    u = api.como(quien)
    r = getattr(u, metodo)(ruta, json=body) if body is not None else getattr(u, metodo)(ruta)
    esperado = ESPERADO[accion][QUIEN.index(quien)]
    assert r.status_code == esperado, f"{quien} · {accion}: {r.status_code} (esperado {esperado}) {r.text[:200]}"
