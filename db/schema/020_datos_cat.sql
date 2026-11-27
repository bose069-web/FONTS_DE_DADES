-- Font de Dades (CAT) · Esquema v1.1 · 020 Datos del CAT (fuente de los informes)
-- Periodicidad mensual: `periodo` es siempre el primer día del mes.

CREATE TABLE consorciado (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    comarca_id        smallint NOT NULL REFERENCES comarca (id),
    nombre            text NOT NULL UNIQUE,
    tipo              tipo_consorciado NOT NULL,
    poblacion         integer CHECK (poblacion >= 0),
    dotacion_m3_anio  numeric(14, 2) CHECK (dotacion_m3_anio >= 0),
    activo            boolean NOT NULL DEFAULT true,
    CHECK (tipo = 'municipio' OR poblacion IS NULL)        -- la población solo aplica a municipios
);

CREATE TABLE punto_entrega (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    consorciado_id  bigint NOT NULL REFERENCES consorciado (id),
    nombre          text NOT NULL UNIQUE,
    deposito        text,
    lat             numeric(9, 6) CHECK (lat BETWEEN -90 AND 90),
    lon             numeric(9, 6) CHECK (lon BETWEEN -180 AND 180)
);

CREATE TABLE suministro (
    punto_id          bigint NOT NULL REFERENCES punto_entrega (id),
    periodo           date NOT NULL CHECK (extract(day FROM periodo) = 1),
    volumen_m3        numeric(14, 2) NOT NULL CHECK (volumen_m3 >= 0),
    caudal_medio_m3s  numeric(10, 5) NOT NULL CHECK (caudal_medio_m3s >= 0),
    PRIMARY KEY (punto_id, periodo)
);

CREATE TABLE facturacion (
    periodo         date NOT NULL CHECK (extract(day FROM periodo) = 1),
    consorciado_id  bigint NOT NULL REFERENCES consorciado (id),
    m3_facturados   numeric(14, 2) NOT NULL CHECK (m3_facturados >= 0),
    tarifa_eur_m3   numeric(8, 4) NOT NULL CHECK (tarifa_eur_m3 > 0),
    importe_eur     numeric(16, 2) GENERATED ALWAYS AS (round(m3_facturados * tarifa_eur_m3, 2)) STORED,
    PRIMARY KEY (periodo, consorciado_id)
);

CREATE TABLE instalacion (
    id          smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre      text NOT NULL UNIQUE,
    tipo        tipo_instalacion NOT NULL,
    comarca_id  smallint NOT NULL REFERENCES comarca (id)
);

CREATE TABLE consumo_energia (
    periodo         date NOT NULL CHECK (extract(day FROM periodo) = 1),
    instalacion_id  smallint NOT NULL REFERENCES instalacion (id),
    kwh             numeric(14, 2) NOT NULL CHECK (kwh >= 0),
    PRIMARY KEY (periodo, instalacion_id)
);

CREATE TABLE parametro_calidad (
    id            smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre        text NOT NULL UNIQUE,
    unidad        text NOT NULL,
    limite_legal  numeric,            -- máximo (RD 3/2023); nulo si solo hay mínimo
    limite_min    numeric,            -- mínimo (p. ej. pH o cloro libre); nulo si no hay
    CHECK (limite_legal IS NOT NULL OR limite_min IS NOT NULL),
    CHECK (limite_min IS NULL OR limite_legal IS NULL OR limite_min < limite_legal)
);

CREATE TABLE analitica (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    punto_id      bigint NOT NULL REFERENCES punto_entrega (id),
    parametro_id  smallint NOT NULL REFERENCES parametro_calidad (id),
    fecha         timestamptz NOT NULL,
    valor         numeric NOT NULL,
    cumple        boolean NOT NULL,   -- lo calcula la BD (trigger en 040_reglas.sql)
    laboratorio   text
);

CREATE TABLE proyecto_inversion (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    comarca_id       smallint NOT NULL REFERENCES comarca (id),
    nombre           text NOT NULL UNIQUE,
    presupuesto_eur  numeric(16, 2) NOT NULL CHECK (presupuesto_eur > 0),
    ejecutado_eur    numeric(16, 2) NOT NULL DEFAULT 0 CHECK (ejecutado_eur >= 0),
    avance_pct       numeric(5, 2) NOT NULL DEFAULT 0 CHECK (avance_pct BETWEEN 0 AND 100)
);
