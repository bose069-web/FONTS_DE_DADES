# Tests de regressió · Font de Dades

Richard Enrich · 09/12/2026 (actualitzat: punt 3 i Selenium) · Branca `richard/tests-regressio` (front/back + `izan/integracion-supabase`)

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
| Backend: regressió nova | 121 passed | |
| **Backend total** | **174 passed** | ~60 s |
| Frontend: Playwright | 39 passed | ~65 s |
| Frontend: Selenium | 12 passed | ~45 s |
| **Frontend total** | **51 passed** | ~115 s |

## Backend · `backend/tests/regresion/`

| Fitxer | Què comprova |
|---|---|
| `test_r1_contrato.py` | Totes les rutes del backend són a `openapi.yaml`; totes les crides de `api.js` existeixen al backend; el catàleg d'errors (codi, HTTP, textos CA/ES) no canvia; els codis que mira `api.js` existeixen. |
| `test_r2_esquema.py` | Snapshot dels enumerats, taules i columnes, triggers, RLS i polítiques de l'esquema `cat`; recompte del seed. |
| `test_r3_cifras.py` | Xifres de referència de 8 informes (octubre per comarca, tipus, punt, només municipis/indústries, una comarca, any 2025 per mes, trimestre comparat), el que entén de 9 peticions («Treu les indústries», «Agrupa per mes»…), cadena de canvis i recuperar la v1, i el contingut de l'Excel i el Word. |
| `test_r4_flujo_frontend.py` | El recorregut tal com el fa `api.js`, amb el token de `servidor_dev.py`: càrrega inicial de cada usuari, informe → PDF/Excel/Word → lot → aprova i retorna → el retornat va a un lot nou → departament proposat → enviament → bloqueig. Comprova que cada resposta porta els camps que llegeix `api.js` i que la vectorització no falla en silenci. |
| `test_r5_permisos.py` | Matriu de 17 accions × 5 usuaris amb el codi HTTP esperat (85 casos). |
| `test_r6_lote_cerrado_y_admin.py` | Punt 3: amb el lot tancat, canviar la decisió d'un arxiu enviat respon `DECISION_BLOQUEADA` i no canvia res a la BD; un arxiu no enviat d'un lot tancat respon «El lot ja no està en revisió»; l'admin pot anul·lar un lot sense decisions d'una altra persona (i queda a l'auditoria), però no si té decisions; ni el revisor ni una altra redactora poden. |

## Frontend · `frontend/tests/` (Playwright)

| Fitxer | Què comprova |
|---|---|
| `test_f1_maqueta.py` | Maqueta sola (doble clic a `index.html`): accés bo i dolent, tots els perfils per totes les pantalles sense errors de JavaScript, estructura de cada pantalla (títols, columnes, botons, menú), castellà, canvi d'idioma, sortir, la sessió es manté en recarregar. |
| `test_f2_disseny.py` | Cap pantalla surt per la dreta (1440, 1280 i mòbil 390); Accés i Missatgeria sense scroll; barra lateral de dalt a baix; Nou informe (disseny A del 04/12): botons del mateix ample, camps de 40 px, passos en dues columnes i, en mòbil, una columna i botons de 44 px. |
| `test_f3_api.py` | Maqueta connectada a `servidor_dev.py` amb una BD neta a cada test: accés i usuari inexistent, totes les pantalles amb dades de l'API, Carles aprova i retorna (amb comentari obligatori), Núria torna a revisar un retornat en un lot nou, enviament amb departament proposat, Laia dona d'alta i de baixa un destinatari, sessió caducada torna a l'accés. Punt 3: en un lot tancat, els enviats surten amb el cadenat i sense botons; si el revisor té la pantalla vella i intenta retornar un arxiu ja enviat, veu «L'arxiu ja s'ha enviat: la decisió no es pot canviar.» |

| `selenium/test_s3_api_selenium.py` | **Selenium WebDriver**: els mateixos 12 casos de la maqueta connectada (accés, totes les pantalles amb dades de l'API, aprovar i retornar, tornar a revisar en un lot nou, enviament amb departament proposat, destinataris, sessió caducada) i el punt 3: lot tancat amb cadenat i, amb la pantalla vella, el missatge «L'arxiu ja s'ha enviat». |

Navegador: a Playwright, el seu Chromium; si no hi és, Chrome o Edge (Windows sempre té Edge).
A Selenium, Chrome per defecte (`FDD_NAVEGADOR=edge` per a Edge); Selenium Manager baixa sol el driver que toca.
`FDD_VER=1` obre el navegador a la pantalla per veure com fa els clics.

## Què han trobat ja

1. **La branca `front/back` tenia 11 tests del backend trencats.** La migració v11 que hi ha (la d'Héctor) té
   `pendiente/cambiado` i `titulo/cuerpo`, però el backend i el paquet d'Izan fan servir `propuesto/corregido` i `texto`.
   En exportar, la vectorització fallava en silenci (només un avís al log) i no hi havia departament proposat.
   A `izan/integracion-supabase` ja estava arreglat (és la v11 bona, segons `docs/supabase-cambio-v11.md`),
   però `front/back` no ho tenia. Aquesta branca fusiona totes dues; R2 i R4 ho haurien detectat el mateix dia.
2. **`frontend/config.js` a `front/back` té `AUTH: "supabase"`.** Amb `servidor_dev.py` en local, l'accés va a
   Supabase en lloc de fer servir `/v1/dev/token`, al contrari del que diu aquest README. Els tests ho eviten
   substituint `config.js`, però caldria decidir quin valor va al repositori.
3. **Punt 3, resolt amb el contracte (`openapi.yaml`):**
   - **`DECISION_BLOQUEADA` amb el lot tancat: era un error i està arreglat.** El contracte diu que un arxiu enviat
     no canvia de decisió (`DECISION_BLOQUEADA`), però si el lot ja estava tancat la API responia el genèric
     `VALIDACION` («Revisa les dades del formulari»). A `backend/app/rutas/lotes.py` ara es mira primer si l'arxiu
     està enviat. Ho proven `test_r6_…` (backend) i `test_revisor_con_la_pantalla_vieja_…` (pantalla): tots dos fallen sense l'arreglament.
   - **L'admin pot anul·lar el lot d'una altra persona: és correcte.** El contracte diu «redactor del lot o admin».
     Ara hi ha tests que ho fixen (i que no pot si el lot ja té decisions).
   - Convidar un usuari sense Supabase respon 503: és el que fa el codi quan falta `SUPABASE_SERVICE_ROLE_KEY`.

## Canvis fora de les carpetes de tests

- `backend/app/rutas/lotes.py`: l'arreglament de `DECISION_BLOQUEADA` del punt 3 (2 línies canviades d'ordre).
- `backend/tests/conftest.py`: si no hi ha `psql` (Windows amb Postgres a Docker), carrega l'SQL amb psycopg.
  Abans, a Windows, els tests del backend no es podien executar sense instal·lar psql.
