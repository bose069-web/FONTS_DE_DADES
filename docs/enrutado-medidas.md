# Enrutado al departamento · Cuánto acierta

Izan (ETL). 01/12/2026. Modelo de embeddings `bge-m3` en local (Ollama), margen mínimo 0,02.

## Qué se ha medido

Al exportar un informe, el backend propone a qué departamento enviarlo. El perfil de cada
departamento es su descripción más las exportaciones que ya se le han confirmado. En Supabase
todavía no hay ninguna, así que al principio propone solo con las descripciones.

Pregunta: ¿acierta lo bastante desde el primer día o hay que cargar el histórico (52 exportaciones)?

Base local del ETL con las 52 exportaciones de muestra (`fdd-datos demo`). Para cada número de
muestras confirmadas por departamento se hacen 30 sorteos y se propone el resto
(`etl/scripts/curva_enrutado.py`).

## Resultados

| Muestras por departamento | Acierto | «Revísala» | Propone mal |
|---|---|---|---|
| 0, Obres con la descripción antigua | 80,8 % | 7,7 % | **11,5 %** |
| 0 (descripción nueva de Obres) | 82,7 % | 17,3 % | 0 % |
| 1 | 94,0 % | 5,3 % | 0,6 % |
| 2 | 94,8 % | 4,4 % | 0,8 % |
| 3 | 97,4 % | 2,2 % | 0,5 % |
| 5 | 98,7 % | 1,1 % | 0,2 % |
| Todo el histórico (dejando uno fuera) | 100 % | 0 % | 0 % |

## Conclusiones

- **No hace falta cargar el histórico en Supabase.** Con una sola confirmación por departamento ya
  pasa del 94 %, y las primeras exportaciones de la demo lo entrenan.
- **Obres se quedaba los informes de inversiones.** Obres no tiene muestras y su descripción hablaba
  de «inversions en infraestructures», igual que la de Econòmic («cartera d'inversions i obres»).
  En frío proponía 6 informes de Econòmic a Obres. Proponer mal es peor que «revísala»: se puede
  confirmar sin mirar. La descripción de Obres ahora está en el paquete del ETL (`vector.py`, `OBR`)
  y no habla de inversiones; el backend la usa para `obres`.
- Los errores que quedan son casi todos de Econòmic, el departamento con informes más variados.

## Límites

- **Los datos son sintéticos** y salen de las mismas plantillas: con documentos reales el acierto
  será menor. Sirve para comparar opciones (descripciones, modelos, margen), no como cifra final.
- Obres y Sistemes no tienen ninguna muestra: solo se mide que no roben informes a los demás.

## bge-m3 frente a snowflake-arctic-embed2

Mismos datos y mismo script. Los dos son abiertos (MIT / Apache 2.0), van en Ollama, sacan 1024
dimensiones (no hay que tocar la base) y tardan lo mismo (10 s la demo entera). El margen se ha
ajustado a cada modelo: con 0,02, snowflake proponía mal el 5,8 % en frío.

| Muestras por departamento | bge-m3 (margen 0,02) | snowflake (margen 0,04) |
|---|---|---|
| 0 | 82,7 % · 17,3 % revísala · 0 % mal | 86,5 % · 13,5 % revísala · 0 % mal |
| 1 | **94,0 %** · 5,3 % · 0,6 % mal | 86,6 % · 11,6 % · 1,8 % mal |
| 3 | **97,4 %** · 2,2 % · 0,5 % mal | 93,9 % · 5,2 % · 0,9 % mal |
| 5 | **98,7 %** · 1,1 % · 0,2 % mal | 96,0 % · 3,1 % · 1,0 % mal |

Snowflake acierta algo más con solo las descripciones, pero en cuanto hay confirmaciones (que es lo
normal desde la primera semana) bge-m3 acierta más y se equivoca menos. **Se mantiene bge-m3.**

## Pendiente

- **Andrés:** ¿el informe de inversiones lo recibe Econòmic u Obres? En los datos de prueba va a
  Econòmic. Si es de Obres, se cambia la plantilla en los datos de prueba, no la descripción.
- **Dani y Marco:** el mismo script sirve para comparar otros modelos de embeddings
  (`FDD_EMBED_MODELO=…`, rehaciendo antes la demo con ese modelo).
