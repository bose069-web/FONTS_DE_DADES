"""B6 · Catálogo de errores de la API, en catalán (interfaz) y castellano.

Cada error tiene un código estable (el frontend decide con el código, no con el texto).
"""
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import psycopg

CATALOGO: dict[str, tuple[int, str, str]] = {
    "NO_AUTENTICADO": (401, "Cal iniciar sessió.", "Hay que iniciar sesión."),
    "SIN_PERMISO": (403, "No tens permís per fer això.", "No tienes permiso para hacer esto."),
    "SIN_ROLES": (403, "El teu usuari encara no té cap rol. Demana-ho a l'administració.",
                  "Tu usuario todavía no tiene ningún rol. Pídelo a administración."),
    "NO_ENCONTRADO": (404, "No s'ha trobat.", "No se ha encontrado."),
    "VALIDACION": (422, "Revisa les dades del formulari.", "Revisa los datos del formulario."),
    "PERIODO_SIN_DATOS": (422, "No hi ha dades per a aquest període.", "No hay datos para este periodo."),
    "CAMBIO_PENDIENTE": (409, "Ja hi ha un canvi pendent. Confirma'l o descarta'l abans de demanar-ne un altre.",
                         "Ya hay un cambio pendiente. Confírmalo o descártalo antes de pedir otro."),
    "PETICION_NO_ENTENDIDA": (422, "No he entès la petició. Prova amb «Treu les indústries» o «Agrupa per mes».",
                              "No he entendido la petición. Prueba con «Quita las industrias» o «Agrupa por mes»."),
    "REVISOR_ES_REDACTOR": (422, "No pots ser revisor del teu propi lot.", "No puedes ser revisor de tu propio lote."),
    "REVISOR_SIN_ROL": (422, "Aquesta persona no té el rol de revisor.", "Esta persona no tiene el rol de revisor."),
    "ARCHIVO_EN_OTRO_LOTE": (409, "Algun arxiu ja és en un altre lot.", "Algún archivo ya está en otro lote."),
    "ARCHIVO_BLOQUEADO": (409, "Aquest arxiu ja s'ha enviat i no es pot canviar.",
                          "Este archivo ya se ha enviado y no se puede cambiar."),
    "LOTE_CON_DECISIONES": (409, "No es pot anul·lar un lot amb decisions preses.",
                            "No se puede anular un lote con decisiones tomadas."),
    "COMENTARIO_OBLIGATORIO": (422, "Escriu un comentari per poder retornar l'arxiu.",
                               "Escribe un comentario para poder retornar el archivo."),
    "DECISION_BLOQUEADA": (409, "L'arxiu ja s'ha enviat: la decisió no es pot canviar.",
                           "El archivo ya se ha enviado: la decisión no se puede cambiar."),
    "ENVIO_VACIO": (422, "Tria almenys un arxiu i un destinatari.", "Elige al menos un archivo y un destinatario."),
    "ARCHIVO_NO_APROBADO": (422, "Només es poden enviar arxius aprovats que encara no s'han enviat.",
                            "Solo se pueden enviar archivos aprobados que todavía no se han enviado."),
    "DESTINATARIO_CON_ENVIOS": (409, "No es pot esborrar un destinatari que ja ha rebut enviaments. Desactiva'l.",
                                "No se puede borrar un destinatario que ya ha recibido envíos. Desactívalo."),
    "EMAIL_REPETIDO": (409, "Ja hi ha algú amb aquest correu.", "Ya hay alguien con este correo."),
    "SIN_VECTORIZAR": (409, "Aquest arxiu encara no s'ha analitzat. Tria el departament a mà.",
                       "Este archivo todavía no se ha analizado. Elige el departamento a mano."),
    "DEPARTAMENTO_SIN_DECIDIR": (422, "Confirma o canvia el departament de cada arxiu abans d'enviar.",
                                 "Confirma o cambia el departamento de cada archivo antes de enviar."),
    "PROPUESTA_YA_RESUELTA": (409, "Aquest arxiu ja està enviat: el departament no es pot desfer.",
                              "Este archivo ya está enviado: el departamento no se puede deshacer."),
}

CAMPOS_CA = {
    "missing": "És obligatori.",
    "too_short": "No pot estar buit.",
    "string_too_short": "No pot estar buit.",
    "int_parsing": "Ha de ser un número enter.",
    "int_type": "Ha de ser un número enter.",
    "date_from_datetime_parsing": "Ha de ser una data (AAAA-MM-DD).",
    "date_parsing": "Ha de ser una data (AAAA-MM-DD).",
    "date_type": "Ha de ser una data (AAAA-MM-DD).",
    "uuid_parsing": "Identificador no vàlid.",
    "literal_error": "Valor no permès.",
    "enum": "Valor no permès.",
    "value_error": "Valor no vàlid.",
    "bool_parsing": "Ha de ser sí o no.",
    "list_type": "Ha de ser una llista.",
}


class ErrorApi(Exception):
    def __init__(self, codigo: str, campos: dict | None = None, detalle: str | None = None, status: int | None = None):
        self.codigo = codigo
        self.campos = campos
        self.detalle = detalle
        self.status = status or CATALOGO[codigo][0]


def cuerpo(codigo: str, campos: dict | None = None, detalle: str | None = None) -> dict:
    _, ca, es = CATALOGO[codigo]
    c = {"codigo": codigo, "missatge": ca, "mensaje": es}
    if campos:
        c["campos"] = campos
    if detalle:
        c["detalle"] = detalle
    return c


def _campo(loc) -> str:
    partes = [str(p) for p in loc if p not in ("body", "query", "path")]
    return ".".join(partes) or "body"


async def manejar_error_api(_: Request, e: ErrorApi):
    return JSONResponse(cuerpo(e.codigo, e.campos, e.detalle), status_code=e.status)


async def manejar_validacion(_: Request, e: RequestValidationError):
    campos = {}
    for err in e.errors():
        campos[_campo(err["loc"])] = CAMPOS_CA.get(err["type"], "Valor no vàlid.")
    return JSONResponse(cuerpo("VALIDACION", campos), status_code=422)


# Errores que vienen de los triggers y restricciones del esquema de Héctor.
_DB = [
    ("Retornar exige un comentario", "COMENTARIO_OBLIGATORIO"),
    ("ya fue enviado", "DECISION_BLOQUEADA"),
    ("ya pertenece a otro lote", "ARCHIVO_EN_OTRO_LOTE"),
    ("no tiene rol de revisor", "REVISOR_SIN_ROL"),
    ("Solo se envían archivos aprobados", "ARCHIVO_NO_APROBADO"),
    ("row-level security", "SIN_PERMISO"),
    ("lote_revision_check", "REVISOR_ES_REDACTOR"),
]


def traducir_db(e: psycopg.Error) -> ErrorApi:
    texto = str(e)
    for patron, codigo in _DB:
        if patron in texto:
            return ErrorApi(codigo)
    if isinstance(e, psycopg.errors.InsufficientPrivilege):
        return ErrorApi("SIN_PERMISO")
    if isinstance(e, psycopg.errors.UniqueViolation):
        return ErrorApi("VALIDACION", detalle="duplicado")
    raise e


async def manejar_db(_: Request, e: psycopg.Error):
    err = traducir_db(e)
    return JSONResponse(cuerpo(err.codigo, err.campos, err.detalle), status_code=err.status)
