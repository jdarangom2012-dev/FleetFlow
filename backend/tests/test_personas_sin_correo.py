"""Personas creadas por la empresa sin correo (Juan, 2026-12-04).

Criterios de aceptación:
CA-1 El Dueño o Administrador crea un conductor con nombre y celular, sin correo; el sistema genera usuario y contraseña
     temporal, los muestra una sola vez y ofrece el mensaje para WhatsApp.
CA-2 El conductor queda también en Conductores, vinculado a su cuenta (o se vincula al conductor que ya existía).
CA-3 Con la contraseña temporal, la app pide crear la propia y deja entrar sin pasar por el panel web.
CA-4 La empresa no puede crear Dueños ni Administradores, ni repetir usuario o correo de la plataforma.
CA-5 La empresa da una nueva contraseña temporal sin correo, solo a personas exclusivamente suyas y que no sean
     Dueño ni Administrador; cierra sus sesiones del celular.
CA-6 Aislamiento: una empresa no ve ni restablece personas de otra. Todo queda en la auditoría.
CA-7 La invitación por correo sigue funcionando como opción secundaria.
"""

import re
from urllib.parse import unquote

import pytest
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import Client

from apps.accounts import members
from apps.accounts.models import Invitation, Membership, MembershipRole, User
from apps.audit.models import AuditEvent
from apps.core import context
from apps.fleet.models import Driver

from .conftest import PASSWORD, make_member, make_tenant
from .test_comercial import panel_client

pytestmark = pytest.mark.django_db
NEW = "Mi-clave-propia-2026!"


@pytest.fixture(autouse=True)
def _clean():
    cache.clear()
    yield
    cache.clear()


def admin_of(t, roles=("ADMIN",)):
    return panel_client(make_member(t, roles=roles), t)


def create(client, **data):
    payload = {"action": "create", "full_name": "Carlos Andrés Ríos Ficticio", "roles": ["DRIVER"], "phone": "300 123 4567"}
    payload.update(data)
    return client.post("/app/usuarios/", payload)


def shown_password(resp) -> str:
    m = re.search(r'data-testid="clave-temporal">([A-Za-z0-9-]+)<', resp.content.decode())
    assert m, resp.content.decode()[:3000]
    return m.group(1)


def api_login(ident, password):
    return Client().post("/api/v1/auth/login", {"email": ident, "password": password}, content_type="application/json")


# ------------------------------------------------------------------- CA-1 y CA-2


def test_crear_conductor_sin_correo_muestra_accesos_y_whatsapp():
    t = make_tenant()
    r = create(admin_of(t))
    assert r.status_code == 200 and r["Cache-Control"] == "no-store"
    html = r.content.decode()
    pwd = shown_password(r)
    user = User.objects.get(username="carlos.rios")
    assert user.email is None and user.must_change_password and user.check_password(pwd)
    assert "https://wa.me/573001234567?text=" in html
    text = unquote(re.search(r'href="https://wa.me/\d+\?text=([^"]+)"', html).group(1))
    assert "Usuario: carlos.rios" in text and f"Contraseña temporal: {pwd}" in text
    with context.tenant_context(t.id):
        d = Driver.objects.get(user=user)
        assert d.full_name == "Carlos Andrés Ríos Ficticio" and d.phone == "300 123 4567"
        m = Membership.objects.get(user=user)
        assert m.status == "ACTIVA" and m.role_codes == {"DRIVER"}
    with context.tenant_context(t.id):
        assert AuditEvent.objects.filter(action="Persona creada por la empresa", tenant=t).exists()
    assert len(mail.outbox) == 0


def test_la_contrasena_no_se_vuelve_a_mostrar():
    t = make_tenant()
    c = admin_of(t)
    pwd = shown_password(create(c))
    assert pwd not in c.get("/app/usuarios/").content.decode()


def test_usuario_sugerido_no_se_repite_y_respeta_el_escrito():
    t = make_tenant()
    c = admin_of(t)
    create(c)
    create(c, phone="")
    create(c, full_name="Otra Persona Ficticia", username="Conductor.07")
    assert set(User.objects.filter(username__startswith="carlos.rios").values_list("username", flat=True)) == {
        "carlos.rios",
        "carlos.rios2",
    }
    assert User.objects.filter(username="conductor.07").exists()


def test_vincula_el_conductor_que_ya_existia_sin_duplicarlo():
    t = make_tenant()
    with context.tenant_context(t.id):
        d = Driver.objects.create(full_name="Pedro Ficticio", phone="3109998877")
    c = admin_of(t)
    create(c, full_name="Pedro Ficticio", driver=str(d.pk), phone="")
    with context.tenant_context(t.id):
        assert Driver.objects.filter(deleted_at__isnull=True).count() == 1
        d.refresh_from_db()
        assert d.user.username == "pedro.ficticio"


def test_con_correo_opcional_tambien_sirve_el_correo():
    t = make_tenant()
    pwd = shown_password(create(admin_of(t), email="Carlos@Correo-Ficticio.test"))
    assert api_login("carlos@correo-ficticio.test", pwd).json()["code"] == "password_change_required"


def test_despachador_sin_correo_recibe_enlace_del_panel():
    t = make_tenant()
    r = create(admin_of(t), roles=["DISPATCHER"], full_name="Diana Ficticia")
    assert "/app/" in r.content.decode() and not Driver.all_objects.filter(full_name="Diana Ficticia").exists()


# ------------------------------------------------------------------------ CA-3


def test_primer_ingreso_en_la_app_crea_su_contrasena_y_entra():
    t = make_tenant()
    pwd = shown_password(create(admin_of(t)))
    r = api_login("carlos.rios", pwd)
    assert r.status_code == 403 and "access" not in r.json()
    assert "/app/" in r.json()["title"]  # la app anterior solo muestra el texto: debe decir dónde cambiarla
    token = r.json()["change_token"]
    weak = Client().post("/api/v1/auth/password/temporary", {"change_token": token, "new_password": "123"}, content_type="application/json")
    assert weak.status_code == 400 and weak.json()["code"] == "password_rejected"
    ok = Client().post("/api/v1/auth/password/temporary", {"change_token": token, "new_password": NEW}, content_type="application/json")
    assert ok.status_code == 200 and ok.json()["access"]
    user = User.objects.get(username="carlos.rios")
    assert not user.must_change_password and user.check_password(NEW)
    # El mismo permiso ya no sirve, y la temporal tampoco.
    again = Client().post("/api/v1/auth/password/temporary", {"change_token": token, "new_password": "Otra-clave-2026!x"}, content_type="application/json")
    assert again.status_code == 401
    assert api_login("carlos.rios", pwd).status_code == 401
    assert api_login("carlos.rios", NEW).status_code == 200


def test_permiso_de_cambio_falso_o_de_otra_temporal_no_sirve():
    t = make_tenant()
    c = admin_of(t)
    pwd = shown_password(create(c))
    token = api_login("carlos.rios", pwd).json()["change_token"]
    bad = Client().post("/api/v1/auth/password/temporary", {"change_token": "x" + token, "new_password": NEW}, content_type="application/json")
    assert bad.status_code == 401
    user = User.objects.get(username="carlos.rios")
    with context.tenant_context(t.id):
        m = Membership.objects.get(user=user)
    c.post(f"/app/usuarios/{m.pk}/contrasena-temporal/")
    stale = Client().post("/api/v1/auth/password/temporary", {"change_token": token, "new_password": NEW}, content_type="application/json")
    assert stale.status_code == 401


def test_contrasena_incorrecta_no_entrega_permiso_de_cambio():
    t = make_tenant()
    create(admin_of(t))
    r = api_login("carlos.rios", "no-es-la-clave-2026")
    assert r.status_code == 401 and "change_token" not in r.json()


# ------------------------------------------------------------------------ CA-4


@pytest.mark.parametrize("role", ["OWNER", "ADMIN"])
def test_la_empresa_no_crea_duenos_ni_administradores(role):
    t = make_tenant()
    r = create(admin_of(t, roles=("OWNER",)), roles=[role])
    assert "Error" in r.content.decode()
    assert not User.objects.filter(username="carlos.rios").exists()
    with pytest.raises(members.MemberError):
        with context.tenant_context(t.id):
            members.create_member(tenant_id=t.id, full_name="X Y", username="xy.z", roles=[role], actor=None)


def test_usuario_y_correo_unicos_en_toda_la_plataforma():
    t1, t2 = make_tenant(), make_tenant()
    create(admin_of(t1), username="pepe.ficticio")
    other = make_member(t2, roles=("DRIVER",))
    c2 = admin_of(t2)
    r = create(c2, username="pepe.ficticio")
    assert "Ese usuario ya existe" in r.content.decode()
    r = create(c2, username="pepe.dos", email=other.email)
    assert "ya tiene cuenta" in r.content.decode()


def test_rol_sin_permiso_no_crea():
    t = make_tenant()
    c = admin_of(t, roles=("DISPATCHER",))
    assert create(c).status_code == 403
    assert not User.objects.filter(username="carlos.rios").exists()


def test_suscripcion_suspendida_no_crea():
    from apps.licensing.models import SubscriptionStatus

    t = make_tenant(status=SubscriptionStatus.SUSPENDED)
    r = create(admin_of(t))
    assert not User.objects.filter(username="carlos.rios").exists()
    assert r.status_code in (200, 302)


def test_la_bd_exige_usuario_o_correo():
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.filter(pk=User.objects.create_user(email=None, username="solo.usuario", password=PASSWORD).pk).update(username=None)


# ------------------------------------------------------------------------ CA-5


def _membership(t, user):
    with context.tenant_context(t.id):
        return Membership.objects.get(user=user)


def test_nueva_contrasena_temporal_sin_correo():
    from rest_framework_simplejwt.tokens import RefreshToken

    t = make_tenant()
    c = admin_of(t)
    first = shown_password(create(c))
    user = User.objects.get(username="carlos.rios")
    user.must_change_password = False
    user.save()
    refresh = RefreshToken.for_user(user)
    r = c.post(f"/app/usuarios/{_membership(t, user).pk}/contrasena-temporal/")
    second = shown_password(r)
    assert second != first and r["Cache-Control"] == "no-store"
    user.refresh_from_db()
    assert user.must_change_password and user.check_password(second)
    rr = Client().post("/api/v1/auth/refresh", {"refresh": str(refresh)}, content_type="application/json")
    assert rr.status_code == 401  # se cerró la sesión del celular
    with context.tenant_context(t.id):
        ev = AuditEvent.objects.filter(action="Contraseña temporal asignada", tenant=t).latest("at")
    assert ev.scope == "TENANT"
    assert len(mail.outbox) == 0


def test_no_restablece_duenos_administradores_ni_a_si_mismo():
    t = make_tenant()
    owner = make_member(t, roles=("OWNER",))
    admin = make_member(t, roles=("ADMIN",))
    c = panel_client(admin, t)
    for target in (owner, admin):
        before = User.objects.get(pk=target.pk).password
        c.post(f"/app/usuarios/{_membership(t, target).pk}/contrasena-temporal/")
        assert User.objects.get(pk=target.pk).password == before


def test_no_restablece_a_quien_tambien_trabaja_en_otra_empresa():
    t1, t2 = make_tenant(), make_tenant()
    shared = make_member(t1, roles=("DRIVER",))
    make_member(t2, roles=("DRIVER",), email=shared.email)
    c = admin_of(t1)
    before = User.objects.get(pk=shared.pk).password
    r = c.post(f"/app/usuarios/{_membership(t1, shared).pk}/contrasena-temporal/")
    assert "Pídelo a NautilusTech" in r.content.decode()
    assert User.objects.get(pk=shared.pk).password == before


# ------------------------------------------------------------------------ CA-6


def test_aislamiento_entre_empresas():
    t1, t2 = make_tenant(), make_tenant()
    create(admin_of(t1))
    user = User.objects.get(username="carlos.rios")
    m = _membership(t1, user)
    c2 = admin_of(t2)
    page = c2.get("/app/usuarios/").content.decode()
    assert "Carlos Andrés Ríos Ficticio" not in page and "Usuario: carlos.rios" not in page
    before = User.objects.get(pk=user.pk).password
    c2.post(f"/app/usuarios/{m.pk}/contrasena-temporal/")
    assert User.objects.get(pk=user.pk).password == before
    with context.tenant_context(t2.id):
        assert not MembershipRole.objects.filter(membership__user=user).exists()


# ------------------------------------------------------------------------ CA-7


def test_invitar_por_correo_sigue_disponible():
    t = make_tenant()
    c = admin_of(t)
    r = c.post("/app/usuarios/", {"action": "invite", "email": "financiera@empresa-ficticia.test", "roles": ["FINANCE"]})
    assert r.status_code == 302
    with context.tenant_context(t.id):
        assert Invitation.objects.filter(email="financiera@empresa-ficticia.test").exists()
    assert len(mail.outbox) == 1


# ------------------------------------------------------------------- utilidades


def test_contrasena_generada_es_corta_y_facil_de_escribir():
    seen = set()
    for _ in range(200):
        p = members.generate_temporary_password()
        assert re.fullmatch(r"[A-HJ-NP-Z][a-z]{2,6}[2-9]{4}", p), p
        seen.add(p)
    assert len(seen) > 150  # distinta para cada persona, nunca una fija


@pytest.mark.parametrize(
    ("phone", "expected"),
    [("300 123 4567", "573001234567"), ("+57 310-000-0000", "573100000000"), ("6041234", ""), ("", "")],
)
def test_numero_whatsapp(phone, expected):
    assert members.whatsapp_number(phone) == expected
