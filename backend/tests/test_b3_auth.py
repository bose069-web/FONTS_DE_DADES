"""B3 · Alta automática de cat.usuario desde auth.users."""


def test_alta_crea_usuario_con_departamento(sql):
    sql("""insert into auth.users (id, email, raw_user_meta_data)
           values ('11111111-1111-4111-8111-111111111111', 'mferrer@cat.example',
                   '{"nombre": "Marc Ferrer", "departamento": "explotacio", "idioma": "es"}')""")
    u = sql("""select u.nombre, u.email::text, d.codigo, u.idioma::text from cat.usuario u
               left join cat.departamento d on d.id = u.departamento_id
               where u.id = '11111111-1111-4111-8111-111111111111'""")
    assert u == [("Marc Ferrer", "mferrer@cat.example", "explotacio", "es")]
    # Sin roles: el admin los pone después
    assert sql("select count(*) from cat.usuario_rol where usuario_id = '11111111-1111-4111-8111-111111111111'") == [(0,)]


def test_sin_metadatos_usa_el_email(sql):
    sql("insert into auth.users (id, email) values ('22222222-2222-4222-8222-222222222222', 'epuig@cat.example')")
    assert sql("select nombre, departamento_id from cat.usuario where id = '22222222-2222-4222-8222-222222222222'") == [("epuig", None)]


def test_cambio_de_email_se_copia_y_borrar_borra(sql):
    sql("insert into auth.users (id, email) values ('33333333-3333-4333-8333-333333333333', 'pserra@cat.example')")
    sql("update auth.users set email = 'pau.serra@cat.example' where id = '33333333-3333-4333-8333-333333333333'")
    assert sql("select email::text from cat.usuario where id = '33333333-3333-4333-8333-333333333333'") == [("pau.serra@cat.example",)]
    sql("delete from auth.users where id = '33333333-3333-4333-8333-333333333333'")
    assert sql("select count(*) from cat.usuario where id = '33333333-3333-4333-8333-333333333333'") == [(0,)]


def test_los_usuarios_de_demo_entran(api):
    r = api.como("nvalls").get("/yo")
    assert r.status_code == 200
    assert r.json()["nombre"] == "Núria Valls" and r.json()["roles"] == ["redactor"]
