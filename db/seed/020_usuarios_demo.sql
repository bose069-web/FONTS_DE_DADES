-- Font de Dades (CAT) · Usuarios de demostración (personas ficticias de la especificación)
-- UUID fijos para que el backend y los tests puedan referirse a ellos.

INSERT INTO usuario (id, departamento_id, nombre, email, idioma)
SELECT u.id::uuid, d.id, u.nombre, u.email, 'ca'
FROM (VALUES
    ('00000000-0000-4000-8000-000000000001', 'EXP', 'Núria Valls',  'nvalls@cat-demo.invalid'),
    ('00000000-0000-4000-8000-000000000002', 'DIR', 'Carles Mas',   'cmas@cat-demo.invalid'),
    ('00000000-0000-4000-8000-000000000003', 'SIS', 'Laia Soler',   'lsoler@cat-demo.invalid'),
    ('00000000-0000-4000-8000-000000000004', 'QUA', 'Jordi Puig',   'jpuig@cat-demo.invalid'),
    ('00000000-0000-4000-8000-000000000005', 'ECO', 'Anna Roig',    'aroig@cat-demo.invalid'),
    ('00000000-0000-4000-8000-000000000006', 'EXP', 'Marc Ferrer',  'mferrer@cat-demo.invalid'),
    ('00000000-0000-4000-8000-000000000007', 'EXP', 'Elena Puig',   'epuig@cat-demo.invalid'),
    ('00000000-0000-4000-8000-000000000008', 'EXP', 'Pau Serra',    'pserra@cat-demo.invalid'),
    ('00000000-0000-4000-8000-000000000009', 'ENE', 'Marta Vidal',  'mvidal@cat-demo.invalid')
) AS u (id, dep, nombre, email)
JOIN departamento d ON d.codigo = u.dep;

INSERT INTO usuario_rol (usuario_id, rol)
SELECT u.id::uuid, u.rol::rol_usuario
FROM (VALUES
    ('00000000-0000-4000-8000-000000000001', 'redactor'),
    ('00000000-0000-4000-8000-000000000002', 'revisor'),
    ('00000000-0000-4000-8000-000000000002', 'redactor'),
    ('00000000-0000-4000-8000-000000000003', 'admin'),
    ('00000000-0000-4000-8000-000000000004', 'redactor'),
    ('00000000-0000-4000-8000-000000000005', 'redactor'),
    ('00000000-0000-4000-8000-000000000006', 'redactor'),
    ('00000000-0000-4000-8000-000000000007', 'redactor'),
    ('00000000-0000-4000-8000-000000000008', 'redactor'),
    ('00000000-0000-4000-8000-000000000009', 'redactor')
) AS u (id, rol);
