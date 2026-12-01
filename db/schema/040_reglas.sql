-- Font de Dades (CAT) · Esquema v1.1 · 040 Reglas de negocio (triggers)
-- Las reglas que no caben en un CHECK. Los mensajes de error van en castellano y empiezan
-- por «FDD:» para que el backend los reconozca y los traduzca a la interfaz.
--
-- Quién hace la acción: el backend hace `SET LOCAL fdd.usuario_id = '<uuid>'` al empezar
-- cada transacción. La auditoría lo lee; si no está, la acción queda como del sistema.

CREATE FUNCTION fdd_usuario_actual() RETURNS uuid
LANGUAGE sql STABLE AS $$
    SELECT nullif(current_setting('fdd.usuario_id', true), '')::uuid
$$;

CREATE FUNCTION fdd_tiene_rol(p_usuario uuid, p_rol rol_usuario) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT 1 FROM usuario_rol WHERE usuario_id = p_usuario AND rol = p_rol)
$$;

-- ---------------------------------------------------------------------------
-- Lotes: el redactor tiene rol de redactor y el revisor, de revisor
-- ---------------------------------------------------------------------------
CREATE FUNCTION fdd_lote_roles() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT fdd_tiene_rol(NEW.redactor_id, 'redactor') THEN
        RAISE EXCEPTION 'FDD: el usuario % no tiene rol de redactor', NEW.redactor_id
            USING ERRCODE = 'check_violation';
    END IF;
    IF NOT fdd_tiene_rol(NEW.revisor_id, 'revisor') THEN
        RAISE EXCEPTION 'FDD: el usuario % no tiene rol de revisor', NEW.revisor_id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER lote_roles BEFORE INSERT OR UPDATE OF redactor_id, revisor_id ON lote_revision
    FOR EACH ROW EXECUTE FUNCTION fdd_lote_roles();

-- ---------------------------------------------------------------------------
-- Incluye: un archivo que ya está en un lote (pendiente o aprobado) no se vuelve a
-- seleccionar. Si se retornó, puede entrar en un lote nuevo.
-- ---------------------------------------------------------------------------
CREATE FUNCTION fdd_incluye_alta() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM incluye
               WHERE archivo_id = NEW.archivo_id AND lote_id <> NEW.lote_id
                 AND decision IN ('pendiente', 'aprobado')) THEN
        RAISE EXCEPTION 'FDD: el archivo % ya está en otro lote', NEW.archivo_id
            USING ERRCODE = 'unique_violation';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER incluye_alta BEFORE INSERT ON incluye
    FOR EACH ROW EXECUTE FUNCTION fdd_incluye_alta();

-- Un archivo enviado ya no cambia de decisión. Solo decide el revisor del lote.
CREATE FUNCTION fdd_incluye_decision() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.decision IS DISTINCT FROM OLD.decision OR NEW.comentario IS DISTINCT FROM OLD.comentario THEN
        IF EXISTS (SELECT 1 FROM envio_archivo
                   WHERE lote_id = OLD.lote_id AND archivo_id = OLD.archivo_id) THEN
            RAISE EXCEPTION 'FDD: el archivo % ya se ha enviado; su decisión no puede cambiar',
                OLD.archivo_id USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.decision <> 'pendiente' AND NEW.decidido_por IS DISTINCT FROM
           (SELECT revisor_id FROM lote_revision WHERE id = NEW.lote_id) THEN
            RAISE EXCEPTION 'FDD: solo el revisor del lote puede decidir'
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER incluye_decision BEFORE UPDATE ON incluye
    FOR EACH ROW EXECUTE FUNCTION fdd_incluye_decision();

-- ---------------------------------------------------------------------------
-- Envío: solo salen archivos aprobados, y un archivo no se manda dos veces al mismo
-- destinatario (salvo que el envío anterior fallara).
-- ---------------------------------------------------------------------------
CREATE FUNCTION fdd_envio_archivo_alta() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_destinatario bigint;
BEGIN
    IF (SELECT decision FROM incluye
        WHERE lote_id = NEW.lote_id AND archivo_id = NEW.archivo_id) <> 'aprobado' THEN
        RAISE EXCEPTION 'FDD: solo se pueden enviar archivos aprobados (archivo %)', NEW.archivo_id
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT destinatario_id INTO v_destinatario FROM envio WHERE id = NEW.envio_id;
    IF EXISTS (SELECT 1 FROM envio_archivo ea JOIN envio e ON e.id = ea.envio_id
               WHERE ea.archivo_id = NEW.archivo_id AND e.destinatario_id = v_destinatario
                 AND e.id <> NEW.envio_id AND e.estado <> 'error') THEN
        RAISE EXCEPTION 'FDD: el archivo % ya se ha enviado a este destinatario', NEW.archivo_id
            USING ERRCODE = 'unique_violation';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER envio_archivo_alta BEFORE INSERT ON envio_archivo
    FOR EACH ROW EXECUTE FUNCTION fdd_envio_archivo_alta();

-- ---------------------------------------------------------------------------
-- Calidad: `cumple` lo calcula la base de datos con los límites del parámetro
-- ---------------------------------------------------------------------------
CREATE FUNCTION fdd_analitica_cumple() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    p parametro_calidad;
BEGIN
    SELECT * INTO p FROM parametro_calidad WHERE id = NEW.parametro_id;
    NEW.cumple := (p.limite_legal IS NULL OR NEW.valor <= p.limite_legal)
              AND (p.limite_min IS NULL OR NEW.valor >= p.limite_min);
    RETURN NEW;
END $$;

CREATE TRIGGER analitica_cumple BEFORE INSERT OR UPDATE OF valor, parametro_id ON analitica
    FOR EACH ROW EXECUTE FUNCTION fdd_analitica_cumple();

-- ---------------------------------------------------------------------------
-- Propuesta de destino: una decisión tomada no se reabre, y al decidir el archivo
-- queda clasificado en el departamento final.
-- ---------------------------------------------------------------------------
CREATE FUNCTION fdd_propuesta_decision() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.estado <> 'propuesto' AND (NEW.estado, NEW.departamento_final_id)
        IS DISTINCT FROM (OLD.estado, OLD.departamento_final_id) THEN
        RAISE EXCEPTION 'FDD: la propuesta % ya está decidida', OLD.id
            USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.estado = 'propuesto' AND NEW.estado <> 'propuesto' THEN
        UPDATE archivo
           SET departamento_id = NEW.departamento_final_id,
               estado_clasificacion = 'clasificado'
         WHERE id = NEW.archivo_id;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER propuesta_decision BEFORE UPDATE ON propuesta_destino
    FOR EACH ROW EXECUTE FUNCTION fdd_propuesta_decision();

-- ---------------------------------------------------------------------------
-- Auditoría
-- ---------------------------------------------------------------------------
CREATE FUNCTION fdd_auditar() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    fila jsonb := to_jsonb(coalesce(NEW, OLD));
    clave text;
BEGIN
    clave := CASE TG_TABLE_NAME
        WHEN 'incluye' THEN (fila ->> 'lote_id') || '/' || (fila ->> 'archivo_id')
        WHEN 'envio_archivo' THEN (fila ->> 'envio_id') || '/' || (fila ->> 'archivo_id')
        ELSE fila ->> 'id' END;
    INSERT INTO auditoria (actor_id, entidad, entidad_id, accion, datos)
    VALUES (fdd_usuario_actual(), TG_TABLE_NAME, clave, lower(TG_OP),
            CASE WHEN TG_OP = 'UPDATE'
                 THEN jsonb_build_object('antes', to_jsonb(OLD), 'despues', to_jsonb(NEW))
                 ELSE fila END);
    RETURN NULL;
END $$;

CREATE TRIGGER auditar AFTER INSERT OR UPDATE OR DELETE ON lote_revision
    FOR EACH ROW EXECUTE FUNCTION fdd_auditar();
CREATE TRIGGER auditar AFTER INSERT OR UPDATE OR DELETE ON incluye
    FOR EACH ROW EXECUTE FUNCTION fdd_auditar();
CREATE TRIGGER auditar AFTER INSERT OR UPDATE OR DELETE ON envio
    FOR EACH ROW EXECUTE FUNCTION fdd_auditar();
CREATE TRIGGER auditar AFTER INSERT OR UPDATE OR DELETE ON envio_archivo
    FOR EACH ROW EXECUTE FUNCTION fdd_auditar();
CREATE TRIGGER auditar AFTER INSERT OR UPDATE OR DELETE ON cambio
    FOR EACH ROW EXECUTE FUNCTION fdd_auditar();
CREATE TRIGGER auditar AFTER INSERT OR UPDATE OR DELETE ON propuesta_destino
    FOR EACH ROW EXECUTE FUNCTION fdd_auditar();
