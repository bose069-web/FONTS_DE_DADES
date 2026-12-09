# Tests de regressió · Font de Dades

Richard Enrich · 09/12/2026 · Branca `richard/tests-regressio` (front/back + `izan/integracion-supabase`)

Serveixen per saber, abans de fusionar res, si un canvi trenca alguna cosa que ja funcionava:
al backend, al frontend o entre els dos.

## Com es fan servir

Cal el Postgres amb pgvector de `docker compose up -d` i les dependències del backend (`arrancar.ps1` les instal·la).

```powershell
.\tests-regressio.ps1                  # tot (Windows)
.\tests-regressio.ps1 -Que backend     # només backend
.\tests-regressio.ps1 -Que frontend    # només frontend
```

```bash
bash tests-regressio.sh                # tot (Linux/macOS)
```

Si un test falla perquè el canvi **és volgut** (una xifra nova, una columna nova, un permís nou):

```powershell
.\tests-regressio.ps1 -Actualitza      # reescriu els snapshots
```

i al commit es veu el diff dels `.json` de `__snapshots__/`: així tothom veu què ha canviat a l'API o a les pantalles.

## Resultat (09/12/2026)

| Part | Tests | Temps |
|---|---|---|
| Backend: tests de Bouba i Izan | 53 passed | |
| Backend: regressió nova | 115 passed | |
| **Backend total** | **168 passed** | ~70 s |
| **Frontend** (Playwright) | **37 passed** | ~65 s |

## Backend · `backend/tests/regresion/`

| Fitxer | Què comprova |
|---|---|
| `test_r1_contrato.py` | Totes les rutes del backend són a `openapi.yaml`; totes les crides de `api.js` existeixen al backend; el catàleg d'errors (codi, HTTP, textos CA/ES) no canvia; els codis que mira `api.js` existeixen. |
| `test_r2_esquema.py` | Snapshot dels enumerats, taules i columnes, triggers, RLS i polítiques de l'esquema `cat`; recompte del seed. |
| `test_r3_cifras.py` | Xifres de referència de 8 informes (octubre per comarca, tipus, punt, només municipis/indústries, una comarca, any 2025 per mes, trimestre comparat), el que entén de 9 peticions («Treu les indústries», «Agrupa per mes»…), cadena de canvis i recuperar la v1, i el contingut de l'Excel i el Word. |
| `test_r4_flujo_frontend.py` | El recorregut tal com el fa `api.js`, amb el token de `servidor_dev.py`: càrrega inicial de cada usuari, informe → PDF/Excel/Word → lot → aprova i retorna → el retornat va a un lot nou → departament proposat → enviament → bloqueig. Comprova que cada resposta porta els camps que llegeix `api.js` i que la vectorització no falla en silenci. |
| `test_r5_permisos.py` | Matriu de 17 accions × 5 usuaris amb el codi HTTP esperat (85 casos). |

## Frontend · `frontend/tests/` (Playwright)

| Fitxer | Què comprova |
|---|---|
| `test_f1_maqueta.py` | Maqueta sola (doble clic a `index.html`): accés bo i dolent, tots els perfils per totes les pantalles sense errors de JavaScript, estructura de cada pantalla (títols, columnes, botons, menú), castellà, canvi d'idioma, sortir, la sessió es manté en recarregar. |
| `test_f2_disseny.py` | Cap pantalla surt per la dreta (1440, 1280 i mòbil 390); Accés i Missatgeria sense scroll; barra lateral de dalt a baix; Nou informe (disseny A del 04/12): botons del mateix ample, camps de 40 px, passos en dues columnes i, en mòbil, una columna i botons de 44 px. |
| `test_f3_api.py` | Maqueta connectada a `servidor_dev.py` amb una BD neta a cada test: accés i usuari inexistent, totes les pantalles amb dades de l'API, Carles aprova i retorna (amb comentari obligatori), Núria torna a revisar un retornat en un lot nou, enviament amb departament proposat, Laia dona d'alta i de baixa un destinatari, sessió caducada torna a l'accés. |

El navegador és el Chromium de Playwright; si no hi és, Chrome o Edge (Windows sempre té Edge).

## Què han trobat ja

1. **La branca `front/back` tenia 11 tests del backend trencats.** La migració v11 que hi ha (la d'Héctor) té
   `pendiente/cambiado` i `titulo/cuerpo`, però el backend i el paquet d'Izan fan servir `propuesto/corregido` i `texto`.
   En exportar, la vectorització fallava en silenci (només un avís al log) i no hi havia departament proposat.
   A `izan/integracion-supabase` ja estava arreglat (és la v11 bona, segons `docs/supabase-cambio-v11.md`),
   però `front/back` no ho tenia. Aquesta branca fusiona totes dues; R2 i R4 ho haurien detectat el mateix dia.
2. **`frontend/config.js` a `front/back` té `AUTH: "supabase"`.** Amb `servidor_dev.py` en local, l'accés va a
   Supabase en lloc de fer servir `/v1/dev/token`, al contrari del que diu aquest README. Els tests ho eviten
   substituint `config.js`, però caldria decidir quin valor va al repositori.
3. **Per confirmar amb Bouba** (els tests guarden com funciona avui):
   - L'admin (Laia) pot anul·lar el lot d'una altra persona.
   - Quan un lot ja està tot decidit i enviat, canviar una decisió respon `VALIDACION` («El lot ja no està en revisió»)
     i no `DECISION_BLOQUEADA`. Bloqueja igual, però el missatge és el genèric.
   - Convidar un usuari sense Supabase respon 503.

## Petit canvi fora de les carpetes de tests

`backend/tests/conftest.py`: si no hi ha `psql` (Windows amb Postgres a Docker), carrega l'SQL amb psycopg.
Abans, a Windows, els tests del backend no es podien executar sense instal·lar psql.
