"""Ingreso con usuario o correo, y acceso asignado por el superadministrador."""

import pytest
from django.conf import settings as dj
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import Client

from apps.accounts import backends, passwords
from apps.accounts.models import User
from apps.accounts.permissions import roles_in
from apps.audit.models import AuditEvent
from apps.core import context

from .conftest import PASSWORD, current_code, make_member, make_staff, make_tenant, staff_client
from .test_comercial import panel_client

pytestmark = pytest.mark.django_db
ADMIN = "/" + dj.ADMIN_URL
TEMP, NEW = "Temporal-Segura-2026!", "Propia-y-larga-2026!"


@pytest.fixture(autouse=True)
def _clean():
    cache.clear()
    yield
    cache.clear()


def named(t, username="juan.perez", **kw):
    u = make_member(t, **kw)
    User.objects.filter(pk=u.pk).update(username=username)
    u.refresh_from_db()
    return u


def api_login(ident, password=PASSWORD):
    return Client().post("/api/v1/auth/login", {"email": ident, "password": password}, content_type="application/json")


# ----------------------------------------------------------------- ingreso


@pytest.mark.parametrize("ident", ["juan.perez", "JUAN.Perez", "  juan.perez "])
def test_panel_y_app_con_usuario(ident):
    u = named(make_tenant())
    r = Client().post("/app/ingresar/", {"email": ident, "password": PASSWORD})
    assert r.status_code == 302
    assert api_login(ident).status_code == 200 and u.username == "juan.perez"


def test_el_correo_sigue_sirviendo():
    u = named(make_tenant())
    assert api_login(u.email.upper()).status_code == 200
    assert Client().post("/app/ingresar/", {"email": u.email, "password": PASSWORD}).status_code == 302


def test_consola_con_usuario_exige_codigo():
    staff, device = make_staff()
    User.objects.filter(pk=staff.pk).update(username="jefe")
    c = Client()
    data = {"username": "jefe", "password": PASSWORD, "otp_token": ""}
    assert c.post(ADMIN + "login/", data).status_code == 200
    assert c.post(ADMIN + "login/", {**data, "otp_token": current_code(device)}).status_code == 302


def test_un_usuario_de_empresa_no_entra_a_la_consola():
    named(make_tenant())
    assert Client().post(ADMIN + "login/", {"username": "juan.perez", "password": PASSWORD, "otp_token": "000000"}).status_code == 200


@pytest.mark.parametrize("ident", ["nadie", "", " ", "@", "juan.perez'--", "a" * 300])
def test_identificadores_invalidos(ident):
    named(make_tenant())
    assert api_login(ident).status_code in (400, 401)


def test_sin_usuario_no_se_entra_con_vacio():
    make_member(make_tenant())
    assert backends.find("") is None and backends.find(None) is None


def test_mismo_contador_de_intentos_para_usuario_y_correo():
    u = named(make_tenant())
    for i in range(dj.LOGIN_MAX_ATTEMPTS):
        Client().post("/app/ingresar/", {"email": u.email if i % 2 else "juan.perez", "password": "mala"})
    r = Client().post("/app/ingresar/", {"email": "juan.perez", "password": PASSWORD})
    assert "Demasiados intentos" in r.content.decode()


@pytest.mark.parametrize("bad", ["ab", "con espacio", "correo@x.test", "MAYUS", "ñandu", ".punto", "x" * 31])
def test_formato_de_usuario(bad):
    with pytest.raises(ValidationError):
        User(email="a@b.test", username=bad).clean_fields(exclude=["password", "full_name"])


def test_usuario_unico_y_opcional():
    t = make_tenant()
    named(t)
    make_member(t), make_member(t)  # varios sin usuario conviven
    with pytest.raises(IntegrityError), transaction.atomic():
        named(t)


# ------------------------------------------------------- asociar con contraseña


def associate(c, t, **over):
    data = {
        "tenant": t.pk,
        "email": "nueva@empresa-ficticia.test",
        "role": "ADMIN",
        "full_name": "Persona Ficticia",
        "username": "nueva.admin",
        "temp_password": TEMP,
        **over,
    }
    return c.post(ADMIN + "accounts/invitation/add/", data)


def test_asociar_con_usuario_y_contrasena_de_punta_a_punta():
    t = make_tenant()
    c = staff_client(*make_staff())
    assert associate(c, t).status_code == 302 and not mail.outbox  # no hay enlace que enviar
    u = User.objects.get(username="nueva.admin")
    assert u.must_change_password and not u.is_staff and u.check_password(TEMP)
    with context.tenant_context(t.pk, user_id=u.pk):
        assert roles_in(u, t.pk) == {"ADMIN"}
    web = Client()
    assert web.post("/app/ingresar/", {"email": "nueva.admin", "password": TEMP}).status_code == 302
    assert "/contrasena/" in web.get("/app/", follow=False)["Location"]
    same = web.post("/app/contrasena/", {"current": TEMP, "password": TEMP, "password2": TEMP})
    assert "distinta de la temporal" in same.content.decode()
    assert web.post("/app/contrasena/", {"current": TEMP, "password": NEW, "password2": NEW}).status_code == 302
    u.refresh_from_db()
    assert not u.must_change_password and u.check_password(NEW)
    with context.platform_context():
        assert AuditEvent.objects.filter(action="Contraseña temporal asignada", tenant=t).exists()


def test_la_contrasena_no_queda_en_ningun_registro(caplog):
    t = make_tenant()
    associate(staff_client(*make_staff()), t)
    with context.system_context():
        for e in AuditEvent.objects.all():
            assert TEMP not in str(e.changes) + e.reason + e.action
    assert TEMP not in caplog.text


@pytest.mark.parametrize(
    ("over", "text"),
    [
        ({"temp_password": "12345"}, "corta"),
        ({"temp_password": ""}, "asigna también una contraseña"),
        ({"full_name": ""}, "nombre de la persona"),
        ({"username": "con espacio"}, "minúsculas"),
    ],
)
def test_datos_incompletos(over, text):
    t = make_tenant()
    r = associate(staff_client(*make_staff()), t, **over)
    assert r.status_code == 200 and text in r.content.decode()
    assert not User.objects.filter(email="nueva@empresa-ficticia.test").exists()


def test_usuario_repetido():
    t = make_tenant()
    named(t, "nueva.admin")
    assert associate(staff_client(*make_staff()), t).status_code == 200
    assert not User.objects.filter(email="nueva@empresa-ficticia.test").exists()


def test_no_se_cambia_la_contrasena_de_una_cuenta_que_ya_existe():
    a, b = make_tenant(), make_tenant()
    u = make_member(a, roles=("OWNER",))
    r = associate(staff_client(*make_staff()), b, email=u.email)
    assert r.status_code == 200 and "ya tiene cuenta" in r.content.decode()
    u.refresh_from_db()
    assert u.check_password(PASSWORD)


def test_sin_contrasena_sigue_la_invitacion():
    t = make_tenant()
    assert associate(staff_client(*make_staff()), t, username="", temp_password="", full_name="").status_code == 302
    assert mail.outbox and not User.objects.filter(email="nueva@empresa-ficticia.test").exists()


# --------------------------------------------------- cambiar acceso existente


def url_for(t, u):
    return ADMIN + f"tenancy/tenant/{t.pk}/contrasena/{u.pk}/"


def assign(c, t, u, **over):
    return c.post(url_for(t, u), {"action": "assign", "username": "dueno.uno", "password": TEMP, "password2": TEMP, **over})


def test_asignar_cierra_sesiones_y_celulares_y_obliga_a_cambiar():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    web = panel_client(u, t)
    refresh = None
    driver = make_member(t)  # sin MFA para obtener tokens
    refresh = api_login(driver.email).json()["refresh"]
    assert assign(staff_client(*make_staff()), t, u).status_code == 302
    u.refresh_from_db()
    assert u.username == "dueno.uno" and u.must_change_password and u.check_password(TEMP)
    assert web.get("/app/").status_code == 302  # sesión cerrada
    passwords.assign_temporary(driver, TEMP, actor=make_staff()[0], tenant_id=t.pk)
    assert Client().post("/api/v1/auth/refresh", {"refresh": refresh}, content_type="application/json").status_code == 401


def test_la_app_no_deja_entrar_con_la_temporal():
    t = make_tenant()
    u = make_member(t)
    passwords.assign_temporary(u, TEMP, actor=make_staff()[0], tenant_id=t.pk)
    r = api_login(u.email, TEMP)
    assert r.status_code == 403 and r.json()["code"] == "password_change_required" and "access" not in r.json()


def test_la_temporal_no_evita_la_verificacion_en_dos_pasos():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    panel_client(u, t)
    assign(staff_client(*make_staff()), t, u)
    c = Client()
    assert "verificar" in c.post("/app/ingresar/", {"email": "dueno.uno", "password": TEMP})["Location"]
    assert "verificar" in c.get("/app/contrasena/")["Location"]


def test_con_la_temporal_ninguna_pagina_se_abre():
    t = make_tenant()
    u = make_member(t, roles=("AUDITOR",))
    passwords.assign_temporary(u, TEMP, actor=make_staff()[0], tenant_id=t.pk)
    c = Client()
    c.post("/app/ingresar/", {"email": u.email, "password": TEMP})
    for url in ("/app/", "/app/vehiculos/", "/app/empresa/", "/app/reportes/"):
        r = c.get(url)
        assert r.status_code == 302 and "contrasena" in r["Location"], url


@pytest.mark.parametrize(
    ("over", "text"),
    [({"password": "12345", "password2": "12345"}, "corta"), ({"password2": "otra"}, "no coinciden"), ({"username": "X Y"}, "minúsculas")],
)
def test_asignar_con_errores_no_cambia_nada(over, text):
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    r = assign(staff_client(*make_staff()), t, u, **over)
    u.refresh_from_db()
    assert r.status_code == 200 and text in r.content.decode()
    assert u.check_password(PASSWORD) and u.username is None and not u.must_change_password


def test_solo_usuario_sin_tocar_la_contrasena():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    assert assign(staff_client(*make_staff()), t, u, password="", password2="").status_code == 302
    u.refresh_from_db()
    assert u.username == "dueno.uno" and u.check_password(PASSWORD) and not u.must_change_password


def test_soporte_y_empresa_no_asignan():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    assert assign(staff_client(*make_staff(superuser=False)), t, u).status_code == 403
    assert assign(panel_client(u, t), t, u).status_code in (302, 403)
    u.refresh_from_db()
    assert u.check_password(PASSWORD) and u.username is None


def test_no_se_asigna_a_conductores_otras_empresas_ni_personal():
    a, b = make_tenant(), make_tenant()
    driver, other = make_member(a), make_member(b, roles=("OWNER",))
    staff, device = make_staff()
    c = staff_client(staff, device)
    for u in (driver, other, staff):
        assert assign(c, a, u).status_code == 404
    with pytest.raises(ValidationError):
        passwords.assign_temporary(staff, TEMP, actor=staff, tenant_id=a.pk)
