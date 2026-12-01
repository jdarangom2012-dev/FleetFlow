"""Solo el superadministrador nombra Dueños y Administradores."""

import pytest
from django.conf import settings as dj

from apps.accounts import services
from apps.accounts.models import Invitation, InvitationKind, Membership, MembershipRole
from apps.accounts.permissions import assignable_roles, roles_in
from apps.audit.models import AuditEvent
from apps.core import context

from .conftest import PASSWORD, api_as, make_member, make_staff, make_tenant, staff_client
from .test_comercial import panel_client

pytestmark = pytest.mark.django_db
ADMIN = "/" + dj.ADMIN_URL
COMPANY = {"DISPATCHER", "FINANCE", "DRIVER", "AUDITOR"}


@pytest.mark.parametrize(("role", "expected"), [("OWNER", COMPANY), ("ADMIN", COMPANY), ("DRIVER", set()), ("FINANCE", set())])
def test_roles_que_asigna_la_empresa(role, expected):
    assert {str(r) for r in assignable_roles({role})} == expected


@pytest.mark.parametrize("actor", ["OWNER", "ADMIN"])
@pytest.mark.parametrize("role", ["OWNER", "ADMIN"])
def test_la_empresa_no_invita_administradores(actor, role):
    t = make_tenant()
    u = make_member(t, roles=(actor,))
    body = {"email": "x@empresa-ficticia.test", "roles": [role]}
    assert api_as(u, t).post("/api/v1/invitations", body, format="json").status_code == 403
    assert api_as(u, t).post("/api/v1/invitations", {**body, "roles": [role, "DRIVER"]}, format="json").status_code == 403
    panel_client(u, t).post("/app/usuarios/", body)
    with context.tenant_context(t.pk):
        assert not Invitation.objects.exists()
        with pytest.raises(services.InvitationError):
            services.create_invitation(tenant_id=t.pk, email="x@empresa-ficticia.test", roles=[role], invited_by=u)


def test_la_empresa_si_invita_a_los_demas():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    r = api_as(u, t).post("/api/v1/invitations", {"email": "x@empresa-ficticia.test", "roles": sorted(COMPANY)}, format="json")
    assert r.status_code == 201


def patch(actor, t, target, **data):
    with context.tenant_context(t.pk, user_id=actor.pk):
        m = Membership.objects.get(user=target)
    return api_as(actor, t).patch(f"/api/v1/memberships/{m.pk}", {"version": m.version, **data}, format="json")


@pytest.mark.parametrize("actor", ["OWNER", "ADMIN"])
def test_nadie_se_eleva_ni_eleva_a_otros(actor):
    t = make_tenant()
    u, driver = make_member(t, roles=(actor,)), make_member(t)
    for target in (driver, u):
        for roles in (["OWNER", "ADMIN"], ["ADMIN", "OWNER", "DRIVER"]):
            assert patch(u, t, target, roles=roles).status_code == 403
    with context.tenant_context(t.pk, user_id=u.pk):
        assert roles_in(u, t.pk) == {actor} and roles_in(driver, t.pk) == {"DRIVER"}


def test_no_se_quita_el_rol_a_un_administrador():
    t = make_tenant()
    u, adm = make_member(t, roles=("OWNER",)), make_member(t, roles=("ADMIN",))
    assert patch(u, t, adm, roles=["DRIVER"]).status_code == 403


def test_el_dueno_suspende_de_urgencia_pero_no_reactiva():
    t = make_tenant()
    u, adm = make_member(t, roles=("OWNER",)), make_member(t, roles=("ADMIN",))
    assert patch(u, t, adm, status="SUSPENDIDA").status_code == 200
    assert patch(u, t, adm, status="ACTIVA").status_code == 403


def test_un_administrador_no_suspende_a_otro_ni_al_dueno():
    t = make_tenant()
    a, b, o = make_member(t, roles=("ADMIN",)), make_member(t, roles=("ADMIN",)), make_member(t, roles=("OWNER",))
    for target in (b, o):
        assert patch(a, t, target, status="SUSPENDIDA").status_code == 403
    o2 = make_member(t, roles=("OWNER",))
    assert patch(o, t, o2, status="SUSPENDIDA").status_code == 403


def test_una_invitacion_antigua_de_administrador_ya_no_sirve():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    with context.tenant_context(t.pk, user_id=u.pk):
        inv = Invitation(tenant_id=t.pk, email="vieja@empresa-ficticia.test", roles=["ADMIN"], kind=InvitationKind.USER, invited_by=u)
        raw = inv.issue_token()
        inv.save()
    with pytest.raises(services.InvitationError):
        services.accept_invitation(raw_token=raw, password=PASSWORD, full_name="X")


def test_la_empresa_no_revoca_invitaciones_de_nautilustech():
    t = make_tenant()
    u = make_member(t, roles=("OWNER",))
    staff, _ = make_staff()
    inv, _ = services.create_invitation(
        tenant_id=t.pk, email="adm@empresa-ficticia.test", roles=["ADMIN"], invited_by=staff, kind=InvitationKind.INITIAL_OWNER
    )
    assert api_as(u, t).post(f"/api/v1/invitations/{inv.pk}/revoke").status_code == 404
    panel_client(u, t).post(f"/app/usuarios/invitaciones/{inv.pk}/revocar/")
    with context.system_context(tenant_id=t.pk):
        assert Invitation.all_objects.get(pk=inv.pk).revoked_at is None


# ---------------------------------------------------------------- consola


def toggle(c, t, u, reason="Cambio de personal"):
    return c.post(ADMIN + f"tenancy/tenant/{t.pk}/contrasena/{u.pk}/", {"action": "status", "reason": reason})


def test_el_superadministrador_suspende_y_reactiva_con_motivo():
    t = make_tenant()
    u = make_member(t, roles=("ADMIN",))
    c = staff_client(*make_staff())
    toggle(c, t, u, reason=" ")
    assert api_as(u, t).get("/api/v1/tenant").status_code == 200
    toggle(c, t, u)
    assert api_as(u, t).get("/api/v1/tenant").status_code == 403  # corta de inmediato
    toggle(c, t, u)
    assert api_as(u, t).get("/api/v1/tenant").status_code == 200
    with context.platform_context():
        assert AuditEvent.objects.filter(tenant=t, action__startswith="Administrador ", reason="Cambio de personal").count() == 2


def test_soporte_no_suspende_y_no_afecta_a_otra_empresa():
    a, b = make_tenant(), make_tenant()
    u, other = make_member(a, roles=("ADMIN",)), make_member(b, roles=("ADMIN",))
    assert toggle(staff_client(*make_staff(superuser=False)), a, u).status_code == 403
    assert toggle(staff_client(*make_staff()), a, other).status_code == 404
    with context.system_context():
        assert set(Membership.all_objects.filter(user__in=[u, other]).values_list("status", flat=True)) == {"ACTIVA"}
        assert MembershipRole.all_objects.filter(membership__user=u).exists()
