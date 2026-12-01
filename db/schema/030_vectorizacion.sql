-- Font de Dades (CAT) · Esquema v1.1 · 030 Vectorización de exportaciones y enrutado
-- Al exportar un informe, su contenido se trocea, se vectoriza en local (Ollama, bge-m3,
-- 1024 dimensiones) y se propone el departamento de destino. Nada se envía sin confirmación.
--
-- Si se cambia de modelo de embeddings con otra dimensión, hay que cambiar vector(1024)
-- aquí y volver a vectorizar (la columna modelo_embedding dice con qué se hizo cada fila).

CREATE TABLE fragmento (
    archivo_id        bigint NOT NULL REFERENCES exportacion (archivo_id) ON DELETE CASCADE,
    orden             smallint NOT NULL CHECK (orden >= 0),
    tipo              tipo_fragmento NOT NULL,
    texto             text NOT NULL CHECK (length(texto) > 0),
    embedding         vector(1024) NOT NULL,
    modelo_embedding  text NOT NULL,
    creado_en         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (archivo_id, orden)
);

CREATE TABLE departamento_perfil (
    departamento_id   smallint PRIMARY KEY REFERENCES departamento (id) ON DELETE CASCADE,
    embedding         vector(1024) NOT NULL,
    modelo_embedding  text NOT NULL,
    n_muestras        integer NOT NULL CHECK (n_muestras >= 0),
    actualizado_en    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE propuesta_destino (
    id                         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    archivo_id                 bigint NOT NULL REFERENCES exportacion (archivo_id) ON DELETE CASCADE,
    departamento_propuesto_id  smallint REFERENCES departamento (id),  -- nulo = «revísala»
    puntuacion                 numeric(5, 4) NOT NULL CHECK (puntuacion BETWEEN -1 AND 1),
    estado                     estado_propuesta NOT NULL DEFAULT 'propuesto',
    departamento_final_id      smallint REFERENCES departamento (id),
    confirmado_por             uuid REFERENCES usuario (id),
    confirmado_en              timestamptz,
    detalle                    jsonb NOT NULL DEFAULT '{}'::jsonb,       -- puntuación por departamento
    creado_en                  timestamptz NOT NULL DEFAULT now(),
    -- propuesto: aún sin decidir · confirmado/corregido: con departamento final, quién y cuándo
    -- (una comprobación por columna: con AND, faltar solo una no se detectaría)
    CHECK ((estado = 'propuesto') = (departamento_final_id IS NULL)),
    CHECK ((estado = 'propuesto') = (confirmado_por IS NULL)),
    CHECK ((estado = 'propuesto') = (confirmado_en IS NULL)),
    -- confirmado = se acepta lo propuesto; corregido = el usuario elige otro
    CHECK (estado <> 'confirmado' OR (departamento_propuesto_id IS NOT NULL
                                      AND departamento_final_id = departamento_propuesto_id)),
    CHECK (estado <> 'corregido' OR departamento_propuesto_id IS NULL
           OR departamento_final_id <> departamento_propuesto_id)
);
-- Una sola propuesta abierta por exportación.
CREATE UNIQUE INDEX propuesta_una_abierta ON propuesta_destino (archivo_id) WHERE estado = 'propuesto';
