# Font de Dades · frontend + backend

Richard Enrich · 27/11/2026

Carpeta única amb la **maqueta v1.0** (frontend) connectada al **backend de Bouba** (FastAPI + PostgreSQL/Supabase).
Tot són dades **sintètiques** i els enviaments estan en mode **simulat**.

```
font-de-dades/
├── arrancar.sh            arrenca-ho tot en local
├── docker-compose.yml     Postgres 17 + pgvector: `bd` (aplicació, 5432) i `db` (ETL d'Izan, 5433)
├── frontend/
│   ├── index.html         la maqueta v1.0
│   ├── config.js          on és l'API i com s'inicia la sessió
│   └── api.js             connexió de la maqueta amb l'API
├── etl/                   paquet fdd_datos d'Izan: dades, extracció de text i vectorització (el fa servir el backend)
├── db/                    esquema i catàlegs propis de l'ETL d'Izan (només per a la seva demo i els seus tests)
├── docs/                  guia d'integració d'Izan
└── backend/               el backend de Bouba (app/, tests/, supabase/, openapi.yaml…)
    ├── .env.dev           configuració local (sense Supabase)
    └── scripts/
        ├── servidor_dev.py   API + frontend + inici de sessió de desenvolupament   ← nou
        ├── crear_bd.sh       crea la BD local amb esquema, migracions i dades      ← nou
        └── datos_demo.py     lots, arxius i enviaments de demo via l'API           ← nou
```

**No he tocat res de `backend/app/`.** Només hi he afegit els tres scripts i `.env.dev`.

## Arrencar-ho a Windows

Cal Python 3.12+ i Docker Desktop iniciat. Obre PowerShell en aquesta carpeta i executa:

```powershell
.\arrancar.ps1
```

La primera vegada crea l'entorn virtual, instal·la les dependències i prepara PostgreSQL amb les dades sintètiques.
Després obre **http://localhost:8000** i entra amb `nvalls`, `cmas` o `lsoler` (sense contrasenya).
L'API es veu a **http://localhost:8000/docs**. Atura el servidor amb `Ctrl+C`; la base de dades continua a Docker.
Les execucions següents conserven les dades. Per esborrar i tornar a crear la base de dades de demo:

```powershell
.\arrancar.ps1 -DeNou
```

## Arrencar-ho a Linux/macOS (local, uns 5 minuts)

Cal Python 3.12+ i Docker (o un Postgres 15+ amb pgvector, usuari `postgres` / contrasenya `postgres`).

```bash
docker compose up -d                                   # 1. Postgres amb pgvector
cd backend && python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && cd ..               # 2. dependències del backend
bash arrancar.sh                                       # 3. BD + dades de demo + servidor
```

Obre **http://localhost:8000** i entra amb un dels accessos (`nvalls`, `cmas` o `lsoler`): en local no cal contrasenya.
L'API es veu a http://localhost:8000/docs. `bash arrancar.sh --de-nou` torna a crear la BD des de zero.

## Els tres modes del frontend (`frontend/config.js`)

| Com s'obre | Què passa |
|---|---|
| Doble clic a `frontend/index.html` | **Maqueta sola**, com fins ara: dades al navegador, sense backend. |
| `http://localhost:8000` (servidor_dev.py) | **Connectada a l'API local.** Sessió amb `POST /v1/dev/token` (només usuari). |
| Publicada amb `API_URL` i `AUTH: "supabase"` | **Connectada a Supabase.** Correu i contrasenya de Supabase Auth; cal `SUPABASE_URL` i la clau pública `SUPABASE_ANON_KEY`. |

## Què va per l'API i què no

| Pantalla o acció | Estat |
|---|---|
| Inici de sessió, usuari actual i rols (`/yo`, `/usuarios`) | ✅ API |
| Arxius (llista) i **crear un lot** | ✅ API |
| Lots: llista, detall, **aprova** i **retorna amb comentari** | ✅ API |
| Enviaments: «Per enviar», **departament proposat (Confirma / Canvia / Desfés)**, **envia**, historial | ✅ API (servei de Bouba amb pgvector) |
| Destinataris: alta i baixa (admin) | ✅ API |
| Informe → «Desa a la carpeta» o «Envia a revisió» | ✅ API, **només Subministrament mensual** (el backend encara no fa els informes amb seccions) |
| Generar i canviar l'informe a la pantalla (F1–F7) | ⏳ Encara a la maqueta. L'API ja ho té (`/informes`, `/cambios`); és el pas següent |
| Missatgeria, Tauler, Ajustos, edició d'usuaris | ⏳ A la maqueta: depenen de B7 i de les decisions 1, 8 i 10 de R5 |

Com funciona `api.js`: després de cada acció torna a llegir l'API i ho converteix al format de la maqueta
(`S.lotes`, `S.envios`, `S.destinatarios`, `S.rutas`, `USERS`, `ARCHIVOS`, `DEPTS`). Així les pantalles són les mateixes.
Els errors surten en català o castellà, amb el text que dona el backend.

## Proves fetes

- Backend: `cd backend && pytest -q` → **51 passed** (necessita el Postgres de dalt).
- Navegador, contra l'API local, amb els tres perfils, a 1920 px i en CA i ES, sense errors a la consola:
  Núria confirma, canvia i desfà el departament, envia dos arxius i desa un informe en un lot nou;
  Carles aprova i retorna; Laia dona d'alta i esborra un destinatari; la sessió es manté en recarregar.

## Tests de regressió (Richard · 09/12)

Un sol comandament ho prova tot (Postgres de `docker compose up -d` engegat):

```bash
bash tests-regressio.sh            # Linux/macOS · o: backend | frontend
.\tests-regressio.ps1              # Windows      · o: -Que backend | -Que frontend
```

Resultat el 09/12: **backend 174 passed** (53 de Bouba/Izan + 121 de regressió) · **frontend 51 passed** (39 Playwright + 12 Selenium).
Detall de què prova cada fitxer: [`docs/tests-regressio.md`](docs/tests-regressio.md).

- `backend/tests/regresion/`: contracte API ↔ `openapi.yaml` ↔ `api.js`, esquema de la BD, xifres de referència
  dels informes i exportacions, el recorregut complet com el fa el frontend, la matriu de permisos per rol
  i el lot tancat (`DECISION_BLOQUEADA`) i l'anul·lació per l'admin.
- `frontend/tests/`: Playwright amb la maqueta sola (file://), el disseny (scroll, barra lateral, Nou informe)
  i la maqueta connectada a `servidor_dev.py` amb una BD de tests.
- `frontend/tests/selenium/`: els mateixos casos de la maqueta connectada amb Selenium WebDriver (Chrome o Edge).
- Si un canvi és volgut, s'actualitzen els snapshots (`ACTUALIZAR_SNAPSHOTS=1` o `-Actualitza`) i es revisa el diff dels `.json`.

## Integració amb l'ETL d'Izan (Bouba · 30/11)

La branca `izan/etl-datos` està fusionada aquí. El backend fa servir el paquet d'Izan (`etl/`, `fdd_datos`)
per al **departament proposat**; ja no té un servei propi duplicat.

- **Taules:** `fragmento`, `departamento_perfil` i `propuesta_destino` són les d'Izan (`db/schema/030`),
  posades a l'esquema `cat` d'Héctor amb RLS (`backend/supabase/migrations/…v11_vectorizacion…`). Estats
  `propuesto` / `confirmado` / `corregido`; sense prou marge entre el 1r i el 2n departament queda en blanc («revísala»).
- **Quan:** en exportar (F8) el backend guarda l'arxiu i, **en una altra transacció**, el trosseja, en fa els
  vectors i proposa el departament (`extraer`, `proponer`). Si falla (sense Ollama o sense text), l'exportació es
  queda feta i la redactora tria el departament a mà.
- **Qui decideix:** la redactora del lot, mentre l'arxiu no s'hagi enviat. En decidir, l'arxiu queda classificat
  (regla d'Izan) i es recalculen els perfils (`actualizar_perfiles`). «Desfés» esborra la decisió i torna a proposar.
- **Model:** `EMBEDDINGS=ollama` (bge-m3, producció) o `EMBEDDINGS=hashing` (sense model, per a la demo i els tests).
- **Codis de departament:** Izan fa servir `EXP`, `QUA`…; Héctor `explotacio`, `qualitat`… El backend tradueix les
  descripcions d'Izan als codis d'Héctor. Cal triar-ne uns per a tots (vegeu més avall).

Respostes a les preguntes de `docs/integracion-backend.md`: Python (s'importa el paquet) · en segon pla
després d'exportar · decideix la redactora del lot · perfils després de cada decisió · sí, disc compartit (`ALMACEN_DIR`).

Proves: `cd backend && pytest -q` → **51 passed** · `cd etl && pytest -m "not ollama"` → **42 passed**.

**Pendent de decidir entre Héctor i Izan:** hi ha dos esquemes de base de dades (el d'Héctor amb RLS, que fa
servir l'aplicació, i el d'Izan a `db/`). Ara conviuen; caldria quedar-se amb un sol esquema i uns sols codis.

## Coses que he trobat (per a Bouba i Héctor)

1. **Tornar a posar en un lot un arxiu retornat.** Decidit amb Bouba (30/11): **el retornat surt del lot**
   (opció 2), pendent de confirmar amb Héctor per l'esquema.
   - **Frontend (fet):** al lot, la redactora té el botó «Torna-ho a revisar» als arxius retornats. Obre «Crea un lot»
     amb l'arxiu, el mateix revisor i el missatge «Nova versió de … (retornat al lot …)». També es pot fer des
     d'Arxius. El lot original continua mostrant l'arxiu com a «Retornat» (historial).
   - **Backend (fet per Bouba, 30/11):** `crear_lote` i el trigger `cat.validar_archivo_en_lote()` ja no compten
     els arxius retornats (migració `…retornado_sale_del_lote_pendiente_hector.sql`, pendent que Héctor la revisi).
   - **Per decidir:** què passa amb el lot original si es queda sense arxius pendents.
2. **Departament dels arxius sense vectors.** Si un arxiu no té fragments, la targeta diu «encara no s'ha analitzat»
   i només deixa triar-lo a mà (el backend ho accepta). Amb les dades de demo tots en tenen.
3. **Els vectors de la demo són sintètics** (`datos_demo.py`): a l'aplicació real els posarà l'ETL d'Izan amb Ollama.
4. **`servidor_dev.py` és només per a local:** el token el signa amb el secret de `.env.dev`. A producció el dona Supabase.
