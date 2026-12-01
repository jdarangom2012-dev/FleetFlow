"""Panel empresarial (requisito 3) y controles de seguridad web."""

import pytest
from django.core import mail
from django.test import Client

from apps.licensing.models import SubscriptionStatus

from .conftest import PASSWORD, add_totp, current_code, make_member, make_staff, make_tenant

pytestmark = pytest.mark.django_db


def login(client, user):
    return client.post("/app/ingresar/", {"email": user.email, "password": PASSWORD})


def test_login_sin_enlace_de_registro():
    html = Client().get("/app/ingresar/").content.decode()
    assert "Pide una invitación" in html
    assert "Crear cuenta" not in html and "registr" not in html.lower()


def test_conductor_entra_y_ve_su_empresa(tenant_a):
    user = make_member(tenant_a, roles=("DRIVER",))
    c = Client()
    r = login(c, user)
    assert r.status_code == 302
    r = c.get("/app/empresa/", follow=True)
    assert r.status_code == 200
    html = r.content.decode()
    assert tenant_a.name in html and "Dashboard" in html
    assert 'href="/app/usuarios/"' not in html  # el menú respeta la matriz RBAC


def test_staff_no_usa_el_panel():
    staff, _ = make_staff()
    c = Client()
    r = login(c, staff)
    assert r.status_code == 200 and "no válidos" in r.content.decode()


def test_dueno_sin_mfa_es_llevado_a_configurarla(tenant_a, settings):
    settings.COMPANY_MFA_REQUIRED = True  # con la exigencia activa
    owner = make_member(tenant_a, roles=("OWNER",))
    c = Client()
    login(c, owner)
    r = c.get("/app/empresa/", follow=True)
    assert r.redirect_chain[-1][0].endswith("/app/seguridad/mfa/")


def test_dueno_con_mfa_invita_por_htmx(tenant_a):
    owner = make_member(tenant_a, roles=("OWNER",))
    device = add_totp(owner)
    c = Client()
    login(c, owner)
    assert c.post("/app/verificar/", {"code": current_code(device)}).status_code == 302
    c.get("/app/empresa/")
    r = c.post("/app/usuarios/", {"email": "conductor.nuevo@empresa-ficticia.test", "roles": ["DRIVER"]}, HTTP_HX_REQUEST="true")
    assert r.status_code == 200 and "Invitación enviada" in r.content.decode()
    assert mail.outbox[-1].to == ["conductor.nuevo@empresa-ficticia.test"]


def test_aceptar_invitacion_web(tenant_a):
    from apps.accounts import services
    from apps.core import context

    owner = make_member(tenant_a, roles=("OWNER",))
    with context.tenant_context(tenant_a.id, user_id=owner.pk):
        _, raw = services.create_invitation(tenant_id=tenant_a.id, email="web@empresa-ficticia.test", roles=["DRIVER"], invited_by=owner)
    c = Client()
    page = c.get(f"/app/invitacion/{raw}/")
    assert page.status_code == 200 and tenant_a.name in page.content.decode()
    r = c.post(f"/app/invitacion/{raw}/", {"full_name": "Persona Web", "password": PASSWORD, "password2": PASSWORD})
    assert r.status_code == 302
    assert c.get(f"/app/invitacion/{raw}/").status_code == 410  # un solo uso


def test_empresa_suspendida_muestra_banner():
    t = make_tenant(status=SubscriptionStatus.SUSPENDED)
    user = make_member(t, roles=("DRIVER",))
    c = Client()
    login(c, user)
    html = c.get("/app/empresa/", follow=True).content.decode()
    assert "Suscripción suspendida" in html and "se conservan" in html


def test_preferencia_de_tema(tenant_a):
    user = make_member(tenant_a, roles=("DRIVER",))
    c = Client()
    login(c, user)
    c.post("/app/tema/", {"theme": "dark"})
    html = c.get("/app/empresa/", follow=True).content.decode()
    assert 'data-theme="dark"' in html


def test_cabeceras_de_seguridad():
    r = Client().get("/app/ingresar/")
    assert "default-src 'self'" in r["Content-Security-Policy"]
    assert r["X-Frame-Options"] == "DENY"
    assert r["X-Content-Type-Options"] == "nosniff"
    assert r["X-Request-ID"]


def test_csrf_obligatorio_en_formularios():
    c = Client(enforce_csrf_checks=True)
    assert c.post("/app/ingresar/", {"email": "x@y.test", "password": "x"}).status_code == 403


def test_redireccion_next_no_permite_sitios_externos(tenant_a):
    user = make_member(tenant_a)
    c = Client()
    r = c.post("/app/ingresar/?next=https://sitio-malicioso.test/", {"email": user.email, "password": PASSWORD})
    assert r.status_code == 302 and "sitio-malicioso" not in r["Location"]


def test_salud():
    assert Client().get("/health/live").json() == {"status": "ok"}
    assert Client().get("/health/ready").status_code == 200
