"""Cambio y recuperación de contraseña de cuentas de empresa."""

import re

import pytest
from django.conf import settings as dj
from django.core import mail
from django.core.cache import cache
from django.test import Client

from apps.accounts import passwords
from apps.audit.models import AuditEvent
from apps.core import context

from .conftest import PASSWORD, api_as, make_member, make_staff, make_tenant, staff_client
from .test_comercial import panel_client

pytestmark = pytest.mark.django_db
ADMIN = "/" + dj.ADMIN_URL
NEW = "Otra-clave-larga-2026!"


@pytest.fixture(autouse=True)
def _clean():
    cache.clear()
    yield
    cache.clear()


def link():
    return re.search(r"http://testserver(/app/contrasena/\S+)", mail.outbox[-1].body)[1]


def forgot(email, c=None):
    return (c or Client()).post("/app/contrasena/olvidada/", {"email": email}, follow=True)


def test_olvide_mi_contrasena_de_punta_a_punta():
    u = make_member(make_tenant(), roles=("ADMIN",))
    forgot(u.email.upper())
    url = link()
    c = Client()
    assert c.get(url).status_code == 200
    assert c.post(url, {"password": NEW, "password2": NEW}).status_code == 302
    u.refresh_from_db()
    assert u.check_password(NEW) and not u.check_password(PASSWORD)
    assert Client().get(url).status_code == 410  # un solo uso
    assert NEW not in str(mail.outbox[-1].body)


def test_no_revela_si_el_correo_existe():
    u = make_member(make_tenant())
    a, b = forgot(u.email), forgot("no-existe@empresa-ficticia.test")
    text = "Si la cuenta existe"
    assert text in a.content.decode() and text in b.content.decode() and len(mail.outbox) == 1


def test_el_personal_interno_y_los_inactivos_no_reciben_enlace():
    staff, _ = make_staff()
    u = make_member(make_tenant())
    u.is_active = False
    u.save()
    forgot(staff.email)
    forgot(u.email)
    assert not mail.outbox


def test_limite_de_solicitudes():
    u = make_member(make_tenant())
    for _ in range(12):
        forgot(u.email)
    assert len(mail.outbox) <= dj.LOGIN_MAX_ATTEMPTS


@pytest.mark.parametrize("bad", ["corta", "123456789012", "password12345"])
def test_contrasena_debil_se_rechaza(bad):
    u = make_member(make_tenant())
    forgot(u.email)
    r = Client().post(link(), {"password": bad, "password2": bad})
    u.refresh_from_db()
    assert r.status_code == 200 and u.check_password(PASSWORD)


def test_no_coinciden():
    u = make_member(make_tenant())
    forgot(u.email)
    r = Client().post(link(), {"password": NEW, "password2": NEW + "x"})
    assert "no coinciden" in r.content.decode()


@pytest.mark.parametrize("path", ["x/y", "MTIz/abc-def", "////", "AAAA/1-1"])
def test_enlaces_invalidos(path):
    assert Client().get(f"/app/contrasena/{path}/").status_code in (404, 410)


def test_el_enlace_vence(settings):
    u = make_member(make_tenant())
    forgot(u.email)
    url = link()
    settings.PASSWORD_RESET_TIMEOUT = -1
    assert Client().get(url).status_code == 410


def test_el_enlace_de_una_persona_no_sirve_para_otra():
    t = make_tenant()
    a, b = make_member(t), make_member(t)
    forgot(a.email)
    token = link().rstrip("/").split("/")[-1]
    forgot(b.email)
    uid_b = link().rstrip("/").split("/")[-2]
    assert passwords.find_user(uid_b, token) is None


def test_cambiar_cierra_los_celulares():
    t = make_tenant()
    u = make_member(t)
    r = Client().post("/api/v1/auth/login", {"email": u.email, "password": PASSWORD}, content_type="application/json").json()
    passwords.change(u, NEW)
    out = Client().post("/api/v1/auth/refresh", {"refresh": r["refresh"]}, content_type="application/json")
    assert out.status_code == 401


def test_el_enlace_no_evita_la_verificacion_en_dos_pasos():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    panel_client(u, t)  # deja MFA activo
    forgot(u.email)
    Client().post(link(), {"password": NEW, "password2": NEW})
    c = Client()
    r = c.post("/app/ingresar/", {"email": u.email, "password": NEW})
    assert r.status_code == 302 and "verificar" in r["Location"]


def test_cambiar_la_propia_pide_la_actual_y_conserva_la_sesion():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    c, other = panel_client(u, t), None
    assert "no es correcta" in c.post("/app/contrasena/", {"current": "x", "password": NEW, "password2": NEW}).content.decode()
    other = Client()
    other.force_login(u)
    assert c.post("/app/contrasena/", {"current": PASSWORD, "password": NEW, "password2": NEW}).status_code == 302
    assert c.get("/app/").status_code == 200
    assert other.get("/app/").status_code == 302  # la otra sesión se cerró


def test_cambiar_la_propia_exige_sesion():
    assert Client().get("/app/contrasena/").status_code == 302


# ---------------------------------------------------------------- consola


def url_for(t, u):
    return ADMIN + f"tenancy/tenant/{t.pk}/contrasena/{u.pk}/"


@pytest.mark.parametrize("role", ["OWNER", "ADMIN"])
def test_superadmin_envia_enlace_y_queda_auditado(role):
    t = make_tenant()
    u = make_member(t, roles=(role,))
    c = staff_client(*make_staff())
    assert "Enviar enlace" in c.get(url_for(t, u)).content.decode() and not mail.outbox  # ver la página no envía nada
    assert c.post(url_for(t, u)).status_code == 302
    assert mail.outbox[-1].to == [u.email]
    u.refresh_from_db()
    assert u.check_password(PASSWORD)  # nadie la cambia por la persona
    with context.platform_context():
        assert AuditEvent.objects.filter(action="Enlace de contraseña enviado", tenant=t).exists()


def test_soporte_no_puede():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    c = staff_client(*make_staff(superuser=False))
    assert c.post(url_for(t, u)).status_code == 403 and not mail.outbox


def test_solo_administradores_de_esa_empresa():
    a, b = make_tenant(), make_tenant()
    driver, other = make_member(a, roles=("DRIVER",)), make_member(b, roles=("OWNER",))
    staff, device = make_staff()
    c = staff_client(staff, device)
    for u in (driver, other, staff):
        assert c.post(url_for(a, u)).status_code == 404
    assert not mail.outbox


def test_el_enlace_en_pantalla_solo_en_desarrollo(settings):
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    c = staff_client(*make_staff())
    for debug in (False, True):
        settings.DEBUG = debug
        assert ("/app/contrasena/" in c.post(url_for(t, u), follow=True).content.decode()) is debug


def test_la_empresa_no_usa_la_consola_para_esto():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    c = panel_client(u, t)
    assert c.post(url_for(t, u)).status_code in (302, 403) and not mail.outbox
    assert api_as(u, t).get("/api/v1/me").status_code == 200
