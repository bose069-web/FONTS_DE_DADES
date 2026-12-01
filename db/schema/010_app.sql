-- Font de Dades (CAT) · Esquema v1.1 · 010 Aplicación
-- Organización, carpetas y archivos, informes, revisión, envío, mensajería y auditoría.

-- ---------------------------------------------------------------------------
-- Organización y usuarios
-- ---------------------------------------------------------------------------
CREATE TABLE departamento (
    id      smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo  text NOT NULL UNIQUE,
    nombre  text NOT NULL UNIQUE
);

CREATE TABLE comarca (
    id      smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo  text NOT NULL UNIQUE,
    nombre  text NOT NULL UNIQUE
);

CREATE TABLE usuario (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    departamento_id  smallint NOT NULL REFERENCES departamento (id),
    nombre           text NOT NULL,
    email            citext NOT NULL UNIQUE,
    idioma           idioma NOT NULL DEFAULT 'ca',
    tema             tema_ui NOT NULL DEFAULT 'sistema',
    activo           boolean NOT NULL DEFAULT true
);

CREATE TABLE usuario_rol (
    usuario_id  uuid NOT NULL REFERENCES usuario (id) ON DELETE CASCADE,
    rol         rol_usuario NOT NULL,
    PRIMARY KEY (usuario_id, rol)
);

CREATE TABLE auditoria (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_id    uuid REFERENCES usuario (id),          -- nulo = acción del sistema
    entidad     text NOT NULL,
    entidad_id  text NOT NULL,
    accion      text NOT NULL,
    datos       jsonb NOT NULL DEFAULT '{}'::jsonb,
    creado_en   timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Carpetas y archivos
-- ---------------------------------------------------------------------------
CREATE TABLE carpeta (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id   uuid NOT NULL REFERENCES usuario (id),
    ruta         text NOT NULL,
    ultima_sync  timestamptz,
    activa       boolean NOT NULL DEFAULT true,
    UNIQUE (usuario_id, ruta)
);

CREATE TABLE archivo (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    carpeta_id            bigint NOT NULL REFERENCES carpeta (id),
    nombre_archivo        text NOT NULL,
    hash                  text,
    periodo               date,                           -- primer día del periodo; nulo = «revísala»
    tipo                  text,
    departamento_id       smallint REFERENCES departamento (id),
    comarca_id            smallint REFERENCES comarca (id),
    estado_clasificacion  estado_clasificacion NOT NULL DEFAULT 'pendiente',
    ocr_confianza         numeric(4, 3) CHECK (ocr_confianza BETWEEN 0 AND 1),
    creado_en             timestamptz NOT NULL DEFAULT now(),
    UNIQUE (carpeta_id, nombre_archivo)
);

-- ---------------------------------------------------------------------------
-- Plantillas, destinatarios e informes
-- ---------------------------------------------------------------------------
CREATE TABLE plantilla_informe (
    id               smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    departamento_id  smallint NOT NULL REFERENCES departamento (id),
    codigo           text NOT NULL UNIQUE,
    nombre           text NOT NULL,
    periodicidad     text NOT NULL CHECK (periodicidad IN ('mensual', 'trimestral', 'anual',
                                                           'eventual'))
);

CREATE TABLE destinatario (
    id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre  text NOT NULL,
    tipo    tipo_destinatario NOT NULL,
    email   citext NOT NULL UNIQUE
);

CREATE TABLE plantilla_destinatario (
    plantilla_id     smallint NOT NULL REFERENCES plantilla_informe (id) ON DELETE CASCADE,
    destinatario_id  bigint NOT NULL REFERENCES destinatario (id) ON DELETE CASCADE,
    PRIMARY KEY (plantilla_id, destinatario_id)
);

CREATE TABLE filtro_guardado (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id    uuid NOT NULL REFERENCES usuario (id) ON DELETE CASCADE,
    plantilla_id  smallint REFERENCES plantilla_informe (id),
    nombre        text NOT NULL,
    criterios     jsonb NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (usuario_id, nombre)
);

CREATE TABLE informe (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    plantilla_id    smallint NOT NULL REFERENCES plantilla_informe (id),
    autor_id        uuid NOT NULL REFERENCES usuario (id),
    periodo_inicio  date NOT NULL,
    periodo_fin     date NOT NULL,
    estado          estado_informe NOT NULL DEFAULT 'borrador',
    creado_en       timestamptz NOT NULL DEFAULT now(),
    CHECK (periodo_fin >= periodo_inicio)
);

-- Cada versión guarda los parámetros (filtros, agrupación) y no solo el resultado.
CREATE TABLE version_informe (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    informe_id            bigint NOT NULL REFERENCES informe (id) ON DELETE CASCADE,
    numero                integer NOT NULL CHECK (numero >= 1),
    filtros               jsonb NOT NULL DEFAULT '{}'::jsonb,
    agrupacion            text,
    resumen               text,
    resumen_generado_por  text,                           -- modelo que redactó el resumen
    creado_en             timestamptz NOT NULL DEFAULT now(),
    UNIQUE (informe_id, numero),
    UNIQUE (id, informe_id)                               -- destino de FK compuestas
);

CREATE TABLE cambio (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    informe_id            bigint NOT NULL REFERENCES informe (id) ON DELETE CASCADE,
    version_origen_id     bigint NOT NULL,
    version_resultado_id  bigint,
    usuario_id            uuid NOT NULL REFERENCES usuario (id),
    peticion              text NOT NULL,
    tipo                  tipo_cambio NOT NULL,
    estado                estado_cambio NOT NULL DEFAULT 'propuesto',
    creado_en             timestamptz NOT NULL DEFAULT now(),
    -- las dos versiones son del mismo informe que el cambio
    FOREIGN KEY (version_origen_id, informe_id) REFERENCES version_informe (id, informe_id),
    FOREIGN KEY (version_resultado_id, informe_id) REFERENCES version_informe (id, informe_id),
    -- un cambio confirmado produce una versión nueva; uno propuesto o descartado, ninguna
    CHECK ((estado = 'confirmado') = (version_resultado_id IS NOT NULL)),
    CHECK (version_resultado_id IS NULL OR version_resultado_id <> version_origen_id)
);
-- Solo puede haber un cambio pendiente a la vez por informe (F5).
CREATE UNIQUE INDEX cambio_un_pendiente ON cambio (informe_id) WHERE estado = 'propuesto';

-- Una exportación es un archivo (especialización) que sale de una versión.
CREATE TABLE exportacion (
    archivo_id   bigint PRIMARY KEY REFERENCES archivo (id) ON DELETE CASCADE,
    version_id   bigint NOT NULL REFERENCES version_informe (id),
    formato      formato_export NOT NULL,
    version_git  text
);

-- ---------------------------------------------------------------------------
-- Revisión y envío
-- ---------------------------------------------------------------------------
CREATE TABLE lote_revision (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    codigo       text NOT NULL UNIQUE,
    redactor_id  uuid NOT NULL REFERENCES usuario (id),
    revisor_id   uuid NOT NULL REFERENCES usuario (id),
    estado       estado_lote NOT NULL DEFAULT 'abierto',
    creado_en    timestamptz NOT NULL DEFAULT now(),
    cerrado_en   timestamptz,
    CHECK (redactor_id <> revisor_id),                    -- nadie revisa su propio lote
    CHECK ((estado = 'cerrado') = (cerrado_en IS NOT NULL))
);

CREATE TABLE incluye (
    lote_id       bigint NOT NULL REFERENCES lote_revision (id) ON DELETE CASCADE,
    archivo_id    bigint NOT NULL REFERENCES archivo (id),
    decision      decision_archivo NOT NULL DEFAULT 'pendiente',
    comentario    text,
    decidido_por  uuid REFERENCES usuario (id),
    decidido_en   timestamptz,
    PRIMARY KEY (lote_id, archivo_id),
    -- retornar exige comentario
    CHECK (decision <> 'retornado' OR length(btrim(coalesce(comentario, ''))) > 0),
    -- una decisión tomada lleva quién y cuándo
    CHECK ((decision = 'pendiente') = (decidido_por IS NULL)),
    CHECK ((decision = 'pendiente') = (decidido_en IS NULL))
);

CREATE TABLE envio (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lote_id          bigint NOT NULL REFERENCES lote_revision (id),
    destinatario_id  bigint NOT NULL REFERENCES destinatario (id),   -- RESTRICT: no se borra
    fecha            timestamptz NOT NULL DEFAULT now(),
    estado           estado_envio NOT NULL DEFAULT 'preparado',
    canal            text NOT NULL DEFAULT 'email',
    UNIQUE (id, lote_id)
);

-- Qué archivo sale en cada envío. La FK a incluye asegura que el archivo es del lote del envío.
CREATE TABLE envio_archivo (
    envio_id    bigint NOT NULL,
    archivo_id  bigint NOT NULL,
    lote_id     bigint NOT NULL,
    PRIMARY KEY (envio_id, archivo_id),
    FOREIGN KEY (envio_id, lote_id) REFERENCES envio (id, lote_id) ON DELETE CASCADE,
    FOREIGN KEY (lote_id, archivo_id) REFERENCES incluye (lote_id, archivo_id)
);

-- ---------------------------------------------------------------------------
-- Mensajería
-- ---------------------------------------------------------------------------
CREATE TABLE mensaje (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    remitente_id  uuid NOT NULL REFERENCES usuario (id),
    informe_id    bigint REFERENCES informe (id) ON DELETE SET NULL,
    lote_id       bigint REFERENCES lote_revision (id) ON DELETE SET NULL,
    asunto        text NOT NULL,
    cuerpo        text NOT NULL,
    creado_en     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE mensaje_receptor (
    mensaje_id  bigint NOT NULL REFERENCES mensaje (id) ON DELETE CASCADE,
    usuario_id  uuid NOT NULL REFERENCES usuario (id),
    leido_en    timestamptz,
    PRIMARY KEY (mensaje_id, usuario_id)
);
