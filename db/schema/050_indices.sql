-- Font de Dades (CAT) · Esquema v1.1 · 050 Índices
-- Índices para las FK que se consultan a menudo y búsqueda vectorial (HNSW, coseno).

CREATE INDEX usuario_departamento   ON usuario (departamento_id);
CREATE INDEX archivo_carpeta        ON archivo (carpeta_id);
CREATE INDEX archivo_departamento   ON archivo (departamento_id);
CREATE INDEX archivo_periodo        ON archivo (periodo);
CREATE INDEX informe_plantilla      ON informe (plantilla_id);
CREATE INDEX informe_autor          ON informe (autor_id);
CREATE INDEX cambio_informe         ON cambio (informe_id);
CREATE INDEX exportacion_version    ON exportacion (version_id);
CREATE INDEX lote_redactor          ON lote_revision (redactor_id);
CREATE INDEX lote_revisor           ON lote_revision (revisor_id);
CREATE INDEX incluye_archivo        ON incluye (archivo_id);
CREATE INDEX envio_lote             ON envio (lote_id);
CREATE INDEX envio_destinatario     ON envio (destinatario_id);
CREATE INDEX envio_archivo_archivo  ON envio_archivo (archivo_id);
CREATE INDEX mensaje_receptor_usr   ON mensaje_receptor (usuario_id) WHERE leido_en IS NULL;
CREATE INDEX auditoria_entidad      ON auditoria (entidad, entidad_id);

CREATE INDEX consorciado_comarca    ON consorciado (comarca_id);
CREATE INDEX punto_consorciado      ON punto_entrega (consorciado_id);
CREATE INDEX suministro_periodo     ON suministro (periodo);
CREATE INDEX facturacion_consorc    ON facturacion (consorciado_id);
CREATE INDEX analitica_punto_fecha  ON analitica (punto_id, fecha);
CREATE INDEX analitica_parametro    ON analitica (parametro_id);

CREATE INDEX propuesta_archivo      ON propuesta_destino (archivo_id);
CREATE INDEX fragmento_embedding    ON fragmento
    USING hnsw (embedding vector_cosine_ops);
