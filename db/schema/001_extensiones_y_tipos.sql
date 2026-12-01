-- Font de Dades (CAT) · Esquema v1.1 · 001 Extensiones y tipos
-- Modelo E-R v1.1 (27/11/2026). PostgreSQL 17 + pgvector.

CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS vector;

-- Organización y usuarios
CREATE TYPE idioma            AS ENUM ('ca', 'es');
CREATE TYPE tema_ui           AS ENUM ('claro', 'oscuro', 'sistema');
CREATE TYPE rol_usuario       AS ENUM ('redactor', 'revisor', 'admin');

-- Documentos e informes
CREATE TYPE estado_clasificacion AS ENUM ('pendiente', 'clasificado', 'revisar');
CREATE TYPE tipo_destinatario AS ENUM ('direccion', 'junta', 'asamblea', 'sanidad', 'aca',
                                       'consorciado', 'otro');
CREATE TYPE estado_informe    AS ENUM ('borrador', 'en_revision', 'aprobado', 'enviado');
CREATE TYPE tipo_cambio       AS ENUM ('filtro', 'agrupacion', 'periodo', 'texto');
CREATE TYPE estado_cambio     AS ENUM ('propuesto', 'confirmado', 'descartado');
CREATE TYPE formato_export    AS ENUM ('pdf', 'xlsx', 'docx');

-- Revisión y envío
CREATE TYPE estado_lote       AS ENUM ('abierto', 'en_revision', 'cerrado');
CREATE TYPE decision_archivo  AS ENUM ('pendiente', 'aprobado', 'retornado');
CREATE TYPE estado_envio      AS ENUM ('preparado', 'enviado', 'error');

-- Datos del CAT
CREATE TYPE tipo_consorciado  AS ENUM ('municipio', 'industria');
CREATE TYPE tipo_instalacion  AS ENUM ('etap', 'bombeo', 'deposito');

-- Vectorización y enrutado (v1.1)
CREATE TYPE tipo_fragmento    AS ENUM ('resumen', 'tabla', 'texto');
CREATE TYPE estado_propuesta  AS ENUM ('propuesto', 'confirmado', 'corregido');
