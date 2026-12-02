-- Font de Dades (CAT) · Catálogos fijos (datos de referencia, no de operación)
-- Los nombres van en catalán porque la interfaz es en catalán por defecto.
-- Los correos son ficticios (dominio .invalid) y los límites de calidad, los del RD 3/2023.

INSERT INTO departamento (codigo, nombre) VALUES
    ('EXP', 'Explotació'),
    ('QUA', 'Qualitat'),
    ('ECO', 'Econòmic'),
    ('ENE', 'Energia'),
    ('DIR', 'Direcció'),
    ('SIS', 'Sistemes');

INSERT INTO comarca (codigo, nombre) VALUES
    ('TGN', 'Tarragonès'),
    ('BCA', 'Baix Camp'),
    ('ACA', 'Alt Camp'),
    ('BPE', 'Baix Penedès'),
    ('CBA', 'Conca de Barberà'),
    ('PRI', 'Priorat'),
    ('BEB', 'Baix Ebre');

INSERT INTO plantilla_informe (departamento_id, codigo, nombre, periodicidad)
SELECT d.id, p.codigo, p.nombre, p.periodicidad
FROM (VALUES
    ('EXP', 'SUBM', 'Subministrament mensual', 'mensual'),
    ('EXP', 'SEQ',  'Informe de sequera',      'trimestral'),
    ('DIR', 'MEM',  'Memòria anual',           'anual'),
    ('QUA', 'QUAL', 'Qualitat de l''aigua',    'mensual'),
    ('ECO', 'FACT', 'Facturació',              'trimestral'),
    ('ENE', 'ENER', 'Consum d''energia',       'mensual'),
    ('ECO', 'INV',  'Inversions',              'trimestral')
) AS p (dep, codigo, nombre, periodicidad)
JOIN departamento d ON d.codigo = p.dep;

INSERT INTO destinatario (nombre, tipo, email) VALUES
    ('Direcció',          'direccion',   'direccio@cat-demo.invalid'),
    ('Junta de Govern',   'junta',       'junta@cat-demo.invalid'),
    ('Assemblea General', 'asamblea',    'assemblea@cat-demo.invalid'),
    ('Salut Pública',     'sanidad',     'salut@cat-demo.invalid'),
    ('ACA',               'aca',         'aca@cat-demo.invalid'),
    ('Consorciats',       'consorciado', 'consorciats@cat-demo.invalid');

INSERT INTO plantilla_destinatario (plantilla_id, destinatario_id)
SELECT p.id, d.id
FROM (VALUES
    ('SUBM', 'direccion'), ('SUBM', 'consorciado'),
    ('SEQ',  'direccion'), ('SEQ',  'aca'), ('SEQ', 'junta'),
    ('MEM',  'asamblea'),
    ('QUAL', 'sanidad'),   ('QUAL', 'consorciado'),
    ('FACT', 'junta'),
    ('ENER', 'direccion'),
    ('INV',  'direccion'), ('INV',  'junta')
) AS x (plantilla, tipo)
JOIN plantilla_informe p ON p.codigo = x.plantilla
JOIN destinatario d ON d.tipo = x.tipo::tipo_destinatario;

-- limite_legal = máximo; limite_min = mínimo
INSERT INTO parametro_calidad (nombre, unidad, limite_legal, limite_min) VALUES
    ('Terbolesa',             'UNF',          1,    NULL),
    ('Clor lliure residual',  'mg/L',         1.0,  0.2),
    ('pH',                    'unitats pH',   9.5,  6.5),
    ('Conductivitat',         'µS/cm',        2500, NULL),
    ('E. coli',               'UFC/100 mL',   0,    NULL),
    ('Trihalometans',         'µg/L',         100,  NULL),
    ('Nitrats',               'mg/L',         50,   NULL),
    ('Clorurs',               'mg/L',         250,  NULL);

INSERT INTO instalacion (nombre, tipo, comarca_id)
SELECT i.nombre, i.tipo::tipo_instalacion, c.id
FROM (VALUES
    ('ETAP de l''Ampolla',          'etap',     'BEB'),
    ('Bombament de l''Ampolla',     'bombeo',   'BEB'),
    ('Bombament del Camp',          'bombeo',   'BCA'),
    ('Dipòsit del Vendrell',        'deposito', 'BPE'),
    ('Dipòsit de Cunit',            'deposito', 'BPE'),
    ('Dipòsit de Vila-seca',        'deposito', 'TGN')
) AS i (nombre, tipo, comarca)
JOIN comarca c ON c.codigo = i.comarca;
