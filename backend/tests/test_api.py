"""API: autenticación, sin registro público, empresa activa, permisos y errores RFC 7807."""

import pytest
from django.core import mail

from apps.core import context
from apps.licensing.models import SubscriptionStatus

from .conftest import PASSWORD, add_totp, api_as, current_code, make_member, make_staff, make_tenant

pytestmark = pytest.mark.django_db


# ----------------------------------------------------------- Sin registro público


@pytest.mark.parametrize("path", ["/api/v1/auth/register", "/api/v1/auth/signup", "/api/v1/signup", "/api/v1/tenants", "/app/registro/"])
def test_no_existe_registro_publico(api, path):
    assert api.post(path, {"email": "x@y.test", "password": "x"}).status_code == 404


# ------------------------------------------------------------------ Login


def test_login_conductor_entrega_tokens(api, tenant_a):
    user = make_member(tenant_a, roles=("DRIVER",))
    r = api.post("/api/v1/auth/login", {"email": user.email, "password": PASSWORD}, format="json")
    assert r.status_code == 200
    assert r.data["token_type"] == "Bearer" and r.data["access"] and r.data["refresh"]


def test_login_error_generico_y_problem_json(api, tenant_a):
    user = make_member(tenant_a)
    r = api.post("/api/v1/auth/login", {"email": user.email, "password": "incorrecta"}, format="json")
    r2 = api.post("/api/v1/auth/login", {"email": "noexiste@empresa-ficticia.test", "password": "incorrecta"}, format="json")
    assert r.status_code == r2.status_code == 401
    assert r.data["title"] == r2.data["title"]
    assert r["Content-Type"].startswith("application/problem+json")
    assert r.data["request_id"]


def test_staff_no_puede_usar_la_api(api):
    staff, _ = make_staff()
    r = api.post("/api/v1/auth/login", {"email": staff.email, "password": PASSWORD}, format="json")
    assert r.status_code == 401


def test_bloqueo_tras_intentos_fallidos(api, tenant_a):
    from django.core.cache import cache

    cache.clear()
    user = make_member(tenant_a)
    for _ in range(5):
        api.post("/api/v1/auth/login", {"email": user.email, "password": "mala"}, format="json")
    r = api.post("/api/v1/auth/login", {"email": user.email, "password": PASSWORD}, format="json")
    assert r.status_code == 429 and r.data["code"] == "too_many_attempts"
    cache.clear()


def test_dueno_sin_mfa_debe_configurarla(api, tenant_a, settings):
    settings.COMPANY_MFA_REQUIRED = True
    owner = make_member(tenant_a, roles=("OWNER",))
    r = api.post("/api/v1/auth/login", {"email": owner.email, "password": PASSWORD}, format="json")
    assert r.status_code == 403 and r.data["code"] == "mfa_setup_required"


def test_login_con_mfa(api, tenant_a):
    owner = make_member(tenant_a, roles=("OWNER",))
    device = add_totp(owner)
    r = api.post("/api/v1/auth/login", {"email": owner.email, "password": PASSWORD}, format="json")
    assert r.status_code == 200 and r.data["mfa_required"] is True
    bad = api.post("/api/v1/auth/mfa/verify", {"mfa_token": r.data["mfa_token"], "code": "000000"}, format="json")
    assert bad.status_code == 401
    device.refresh_from_db()
    assert device.throttling_failure_count == 1  # django-otp frena intentos seguidos
    device.throttle_reset()
    ok = api.post("/api/v1/auth/mfa/verify", {"mfa_token": r.data["mfa_token"], "code": current_code(device)}, format="json")
    assert ok.status_code == 200 and ok.data["access"]


def test_refresh_rotativo_y_reuso_revoca_sesiones(api, tenant_a):
    user = make_member(tenant_a)
    tokens = api.post("/api/v1/auth/login", {"email": user.email, "password": PASSWORD}, format="json").data
    r1 = api.post("/api/v1/auth/refresh", {"refresh": tokens["refresh"]}, format="json")
    assert r1.status_code == 200 and r1.data["refresh"] != tokens["refresh"]
    # Reusar el refresh ya rotado = posible robo: se revocan todas las sesiones.
    reuse = api.post("/api/v1/auth/refresh", {"refresh": tokens["refresh"]}, format="json")
    assert reuse.status_code == 401
    after = api.post("/api/v1/auth/refresh", {"refresh": r1.data["refresh"]}, format="json")
    assert after.status_code == 401


def test_logout_revoca_refresh(tenant_a):
    from rest_framework.test import APIClient

    user = make_member(tenant_a)
    c = APIClient()
    tokens = c.post("/api/v1/auth/login", {"email": user.email, "password": PASSWORD}, format="json").data
    c.credentials(HTTP_AUTHORIZATION="Bearer " + tokens["access"])
    assert c.post("/api/v1/auth/logout", {"refresh": tokens["refresh"]}, format="json").status_code == 204
    assert c.post("/api/v1/auth/refresh", {"refresh": tokens["refresh"]}, format="json").status_code == 401


# -------------------------------------------------------------- Invitaciones


def test_flujo_de_invitacion_un_solo_uso(tenant_a, settings):
    settings.COMPANY_MFA_REQUIRED = True
    owner = make_member(tenant_a, roles=("OWNER",))
    client = api_as(owner, tenant_a)
    r = client.post("/api/v1/invitations", {"email": "Nueva.Persona@Empresa-Ficticia.test", "roles": ["DRIVER", "FINANCE"]}, format="json")
    assert r.status_code == 201, r.data
    assert len(mail.outbox) == 1
    link = next(line for line in mail.outbox[0].body.splitlines() if "/app/invitacion/" in line)
    token = link.rstrip("/").split("/")[-1]
    anon = api_as.__globals__["APIClient"]()
    assert anon.get(f"/api/v1/auth/invitations/{token}").data["email"] == "nueva.persona@empresa-ficticia.test"
    weak = anon.post(f"/api/v1/auth/invitations/{token}/accept", {"full_name": "Nueva", "password": "123"}, format="json")
    assert weak.status_code == 400
    ok = anon.post(f"/api/v1/auth/invitations/{token}/accept", {"full_name": "Nueva", "password": PASSWORD}, format="json")
    assert ok.status_code == 200
    again = anon.post(f"/api/v1/auth/invitations/{token}/accept", {"password": PASSWORD}, format="json")
    assert again.status_code == 410
    me = anon.post("/api/v1/auth/login", {"email": "nueva.persona@empresa-ficticia.test", "password": PASSWORD}, format="json")
    assert me.status_code == 403 and me.data["code"] == "mfa_setup_required"  # tiene rol Financiero


def test_admin_no_puede_invitar_duenos(tenant_a):
    admin = make_member(tenant_a, roles=("ADMIN",))
    add_totp(admin)
    r = api_as(admin, tenant_a).post("/api/v1/invitations", {"email": "otro@empresa-ficticia.test", "roles": ["OWNER"]}, format="json")
    assert r.status_code == 403


def test_no_se_puede_invitar_a_personal_nautilustech(tenant_a):
    staff, _ = make_staff()
    owner = make_member(tenant_a, roles=("OWNER",))
    r = api_as(owner, tenant_a).post("/api/v1/invitations", {"email": staff.email, "roles": ["DRIVER"]}, format="json")
    assert r.status_code == 409


# ---------------------------------------------------------- Empresa activa


def test_me_tenants_con_entitlements(tenant_a, tenant_b):
    user = make_member(tenant_a, roles=("DRIVER",))
    make_member(tenant_b, roles=("AUDITOR",), email=user.email)
    data = api_as(user).get("/api/v1/me/tenants").data
    assert {d["name"] for d in data} == {tenant_a.name, tenant_b.name}
    a = next(d for d in data if d["tenant_id"] == str(tenant_a.id))
    assert a["roles"] == ["DRIVER"]
    assert a["entitlements"]["plan"] == "PROFESIONAL"
    assert a["entitlements"]["licenses"] == {"used": 0, "max": 25}
    assert "GPS" in a["entitlements"]["modules"]


def test_sin_encabezado_de_empresa(tenant_a):
    owner = make_member(tenant_a, roles=("OWNER",))
    r = api_as(owner).get("/api/v1/memberships")
    assert r.status_code == 403 and r.data["code"] == "tenant_access_denied"


def test_encabezado_de_otra_empresa_denegado(tenant_a, tenant_b):
    owner = make_member(tenant_a, roles=("OWNER",))
    r = api_as(owner, tenant_b).get("/api/v1/memberships")
    assert r.status_code == 403 and r.data["code"] == "tenant_access_denied"


def test_listado_solo_de_la_empresa_activa(tenant_a, tenant_b):
    owner = make_member(tenant_a, roles=("OWNER",))
    make_member(tenant_a)
    make_member(tenant_b)
    data = api_as(owner, tenant_a).get("/api/v1/memberships").data
    assert len(data) == 2


def test_id_de_otra_empresa_responde_404(tenant_a, tenant_b):
    owner = make_member(tenant_a, roles=("OWNER",))
    other = make_member(tenant_b)
    from apps.accounts.models import Membership

    with context.system_context():
        other_id = Membership.all_objects.get(user=other).id
    r = api_as(owner, tenant_a).get(f"/api/v1/memberships/{other_id}")
    assert r.status_code == 404


@pytest.mark.parametrize(
    ("role", "path", "expected"),
    [
        ("DRIVER", "/api/v1/memberships", 403),
        ("DISPATCHER", "/api/v1/memberships", 403),
        ("AUDITOR", "/api/v1/memberships", 403),
        ("ADMIN", "/api/v1/memberships", 200),
        ("OWNER", "/api/v1/memberships", 200),
        ("DRIVER", "/api/v1/tenant/subscription", 403),
        ("FINANCE", "/api/v1/tenant/subscription", 200),
        ("AUDITOR", "/api/v1/tenant/subscription", 200),
        ("DRIVER", "/api/v1/audit", 403),
        ("ADMIN", "/api/v1/audit", 403),
        ("AUDITOR", "/api/v1/audit", 200),
        ("DISPATCHER", "/api/v1/tenant", 403),
        ("AUDITOR", "/api/v1/tenant", 200),
    ],
)
def test_matriz_rbac_lectura(tenant_a, role, path, expected):
    user = make_member(tenant_a, roles=(role,))
    assert api_as(user, tenant_a).get(path).status_code == expected


def test_varios_roles_suman_permisos(tenant_a):
    user = make_member(tenant_a, roles=("DRIVER", "AUDITOR"))
    assert api_as(user, tenant_a).get("/api/v1/audit").status_code == 200


def test_suscripcion_es_solo_lectura_para_la_empresa(tenant_a):
    owner = make_member(tenant_a, roles=("OWNER",))
    client = api_as(owner, tenant_a)
    assert client.patch("/api/v1/tenant/subscription", {"max_vehicles": 999}, format="json").status_code == 403
    assert client.get("/api/v1/tenant/subscription").data["licenses"]["max"] == 25
    r = client.post("/api/v1/tenant/subscription/change-requests", {"message": "Necesitamos 30 vehículos"}, format="json")
    assert r.status_code == 202


def test_empresa_suspendida_lee_pero_no_escribe():
    t = make_tenant(status=SubscriptionStatus.SUSPENDED)
    owner = make_member(t, roles=("OWNER",))
    client = api_as(owner, t)
    assert client.get("/api/v1/memberships").status_code == 200
    r = client.post("/api/v1/invitations", {"email": "x@empresa-ficticia.test", "roles": ["DRIVER"]}, format="json")
    assert r.status_code == 403 and r.data["code"] == "subscription_suspended"
    assert client.get("/api/v1/tenant/subscription").data["subscription_status"] == "SUSPENDIDA"


def test_conflicto_de_version(tenant_a):
    owner = make_member(tenant_a, roles=("OWNER",))
    driver = make_member(tenant_a, roles=("DRIVER",))
    client = api_as(owner, tenant_a)
    m = next(x for x in client.get("/api/v1/memberships").data if x["email"] == driver.email)
    ok = client.patch(f"/api/v1/memberships/{m['id']}", {"roles": ["DRIVER", "DISPATCHER"], "version": m["version"]}, format="json")
    assert ok.status_code == 200 and set(ok.data["roles"]) == {"DRIVER", "DISPATCHER"}
    stale = client.patch(f"/api/v1/memberships/{m['id']}", {"roles": ["DRIVER"], "version": m["version"]}, format="json")
    assert stale.status_code == 409 and stale.data["code"] == "version_conflict"


def test_openapi_generado(tenant_a):
    user = make_member(tenant_a)
    r = api_as(user).get("/api/v1/schema/")
    assert r.status_code == 200
    assert b"/api/v1/auth/login" in r.content and b"/api/v1/me/tenants" in r.content


def test_intento_fallido_de_login_queda_auditado(api, tenant_a):
    from apps.audit.models import AuditEvent

    user = make_member(tenant_a)
    api.post("/api/v1/auth/login", {"email": user.email, "password": "incorrecta"}, format="json")
    with context.platform_context():
        assert AuditEvent.objects.filter(category="AUTH", action="Intento fallido de inicio de sesión", actor_label=user.email).exists()
