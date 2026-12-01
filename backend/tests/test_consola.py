"""Consola de superadministración (requisitos 1, 2, 3, 8, 9 y 13 de CLAUDE.md)."""

import pytest
from django.conf import settings
from django.core import mail
from django.test import Client

from apps.accounts.models import Invitation
from apps.audit.models import AuditEvent
from apps.core import context
from apps.licensing.models import Plan, Subscription, SubscriptionChange
from apps.platform_admin.site import site
from apps.tenancy.models import Tenant

from .conftest import PASSWORD, add_totp, current_code, make_member, make_staff, make_tenant, staff_client

pytestmark = pytest.mark.django_db
ADMIN = "/" + settings.ADMIN_URL


def test_consola_solo_registra_modelos_de_plataforma():
    registered = {f"{m._meta.app_label}.{m.__name__}" for m in site._registry}
    assert registered == {
        "tenancy.Tenant",
        "licensing.Subscription",
        "licensing.SubscriptionChange",
        "licensing.Plan",
        "licensing.Module",
        "licensing.PlanPrice",
        "billing.BillingPeriod",
        "billing.Payment",
        "billing.DiscountRule",
        "billing.Promotion",
        "billing.PromotionAssignment",
        "billing.UsageQuota",
        "billing.UsageRecord",
        "accounts.Invitation",
        "accounts.StaffUser",
        "accounts.SupportAccessGrant",
        "audit.AuditEvent",
    }


@pytest.mark.parametrize("role", ["OWNER", "ADMIN", "DRIVER"])
def test_usuarios_de_empresa_no_entran_a_la_consola(tenant_a, role):
    user = make_member(tenant_a, roles=(role,))
    device = add_totp(user)
    c = Client()
    r = c.post(ADMIN + "login/", {"username": user.email, "password": PASSWORD, "otp_token": current_code(device)})
    assert r.status_code == 200  # se queda en el login con error
    assert c.get(ADMIN).status_code == 302
    c.force_login(user)
    assert c.get(ADMIN).status_code == 302  # aun con sesión, sin acceso


def test_staff_sin_codigo_mfa_no_entra():
    staff, _ = make_staff()
    c = Client()
    r = c.post(ADMIN + "login/", {"username": staff.email, "password": PASSWORD})
    assert r.status_code == 200
    assert c.get(ADMIN).status_code == 302
    c.force_login(staff)  # sesión sin verificación OTP
    assert c.get(ADMIN).status_code == 302


def test_staff_con_mfa_entra_y_ve_indicadores():
    make_tenant()
    staff, device = make_staff()
    c = staff_client(staff, device)
    r = c.get(ADMIN)
    assert r.status_code == 200
    html = r.content.decode()
    assert "Inicio de plataforma" in html and "Licencias contratadas" in html
    assert "fonts.googleapis" not in html  # sin CDN externos


def test_login_fallido_queda_auditado():
    staff, _ = make_staff()
    Client().post(ADMIN + "login/", {"username": staff.email, "password": "incorrecta", "otp_token": "000000"})
    with context.platform_context():
        assert AuditEvent.objects.filter(category="ADMIN_ACCESS", action__startswith="Intento fallido").exists()


def test_superadmin_crea_empresa_con_suscripcion_e_invitacion():
    staff, device = make_staff()
    c = staff_client(staff, device)
    plan = Plan.objects.get(code="ESENCIAL")
    r = c.post(
        ADMIN + "tenancy/tenant/add/",
        {
            "name": "Expresos Gamma Ficticio S.A.S.",
            "nit": "900000001-1",
            "timezone": "America/Bogota",
            "plan": plan.pk,
            "max_vehicles": 12,
            "status": "ACTIVA",
            "starts_at": "2026-12-01",
            "ends_at": "2027-11-30",
            "owner_email": "dueno@gamma-ficticio.test",
            "reason": "Alta piloto",
        },
    )
    assert r.status_code == 302, r.content.decode()[:2000]
    with context.platform_context():
        t = Tenant.objects.get(name="Expresos Gamma Ficticio S.A.S.")
        sub = Subscription.objects.get(tenant=t)
        assert (sub.plan.code, sub.max_vehicles, sub.status) == ("ESENCIAL", 12, "ACTIVA")
        assert SubscriptionChange.objects.filter(subscription=sub).count() >= 3
        inv = Invitation.all_objects.get(tenant=t)
        assert inv.kind == "OWNER_INICIAL" and inv.roles == ["OWNER"]
        assert AuditEvent.objects.filter(tenant=t, action="Empresa creada").exists()
    assert mail.outbox and mail.outbox[-1].to == ["dueno@gamma-ficticio.test"]


def test_soporte_solo_lectura():
    make_tenant()
    support, device = make_staff(superuser=False)
    c = staff_client(support, device)
    assert c.get(ADMIN + "tenancy/tenant/").status_code == 200
    assert c.get(ADMIN + "tenancy/tenant/add/").status_code == 403
    with context.platform_context():
        sub = Subscription.objects.first()
    r = c.post(
        ADMIN + f"licensing/subscription/{sub.pk}/change/",
        {"plan": sub.plan_id, "max_vehicles": 999, "starts_at": sub.starts_at, "status": "ACTIVA", "reason": "x"},
    )
    assert r.status_code == 403
    with context.platform_context():
        assert Subscription.objects.get(pk=sub.pk).max_vehicles != 999


def test_cambio_de_licencias_exige_motivo_y_guarda_historial():
    t = make_tenant(max_vehicles=10)
    staff, device = make_staff()
    c = staff_client(staff, device)
    with context.platform_context():
        sub = Subscription.objects.get(tenant=t)
    url = ADMIN + f"licensing/subscription/{sub.pk}/change/"
    data = {
        "plan": sub.plan_id,
        "max_vehicles": 20,
        "price_source": "LISTA",
        "starts_at": sub.starts_at.isoformat(),
        "ends_at": "",
        "status": "ACTIVA",
    }
    r = c.post(url, data)
    assert r.status_code == 200  # sin motivo: el formulario se rechaza
    r = c.post(url, {**data, "reason": "Ampliación aprobada"})
    assert r.status_code == 302
    with context.platform_context():
        assert Subscription.objects.get(pk=sub.pk).max_vehicles == 20
        ch = SubscriptionChange.objects.get(subscription=sub, field="máximo de vehículos")
        assert (ch.old_value, ch.new_value, ch.reason) == ("10", "20", "Ampliación aprobada")


def test_suspender_desde_la_consola_con_confirmacion():
    t = make_tenant()
    staff, device = make_staff()
    c = staff_client(staff, device)
    with context.platform_context():
        sub = Subscription.objects.get(tenant=t)
    r = c.post(ADMIN + "licensing/subscription/", {"action": "suspend_selected", "_selected_action": [sub.pk]})
    assert r.status_code == 200 and "No se elimina ningún dato" in r.content.decode()
    r = c.post(ADMIN + "licensing/subscription/cambiar-estado/", {"ids": str(sub.pk), "target": "SUSPENDIDA", "reason": ""})
    with context.platform_context():
        assert Subscription.objects.get(pk=sub.pk).status == "ACTIVA"  # sin motivo no cambia
    c.post(ADMIN + "licensing/subscription/cambiar-estado/", {"ids": str(sub.pk), "target": "SUSPENDIDA", "reason": "Mora de 60 días"})
    with context.platform_context():
        s = Subscription.objects.get(pk=sub.pk)
        assert s.status == "SUSPENDIDA" and s.suspension_reason == "Mora de 60 días"
        assert Tenant.objects.filter(pk=t.pk).exists()


def test_consola_no_permite_borrar():
    t = make_tenant()
    staff, device = make_staff()
    c = staff_client(staff, device)
    assert c.get(ADMIN + f"tenancy/tenant/{t.pk}/delete/").status_code == 403


# ------------------------------------------- administradores de empresa


def _add(c, **data):
    return c.post(ADMIN + "accounts/invitation/add/", data)


@pytest.mark.parametrize("role", ["OWNER", "ADMIN"])
def test_superadmin_asocia_dueno_o_administrador(role):
    from apps.accounts import services
    from apps.accounts.permissions import roles_in

    t = make_tenant()
    c = staff_client(*make_staff())
    assert _add(c, tenant=t.pk, email="Nueva@empresa-ficticia.test", role=role).status_code == 302
    link = mail.outbox[-1].body
    raw = next(x for x in link.split() if "/invitacion/" in x).rstrip("/").split("/")[-1]
    user = services.accept_invitation(raw_token=raw, password=PASSWORD, full_name="Persona Ficticia")
    assert user.email == "nueva@empresa-ficticia.test" and not user.is_staff
    with context.tenant_context(t.pk, user_id=user.pk):
        assert roles_in(user, t.pk) == {role}
    html = c.get(ADMIN + f"tenancy/tenant/{t.pk}/change/").content.decode()
    assert "nueva@empresa-ficticia.test" in html and "Asociar administrador" in html
    with context.platform_context():
        assert AuditEvent.objects.filter(tenant=t, action="Invitación enviada").exists()


@pytest.mark.parametrize("role", ["DRIVER", "FINANCE", "AUDITOR", "DISPATCHER", "", "SUPER"])
def test_la_consola_no_asocia_otros_roles(role):
    t = make_tenant()
    c = staff_client(*make_staff())
    r = _add(c, tenant=t.pk, email="x@empresa-ficticia.test", role=role)
    assert r.status_code == 200  # el formulario muestra el error
    with context.platform_context():
        assert not Invitation.all_objects.filter(tenant=t).exists()


def test_el_servicio_tampoco_acepta_otros_roles():
    from apps.accounts import services
    from apps.accounts.models import InvitationKind

    t = make_tenant()
    staff, _ = make_staff()
    with pytest.raises(services.InvitationError):
        services.create_invitation(
            tenant_id=t.pk, email="x@empresa-ficticia.test", roles=["DRIVER"], invited_by=staff, kind=InvitationKind.INITIAL_OWNER
        )


def test_correo_interno_o_ya_asociado_muestra_error_claro():
    t = make_tenant()
    staff, device = make_staff()
    member = make_member(t, roles=("ADMIN",))
    c = staff_client(staff, device)
    for email, text in ((staff.email, "cuenta interna"), (member.email, "ya pertenece")):
        r = _add(c, tenant=t.pk, email=email, role="ADMIN")
        assert r.status_code == 200 and text in r.content.decode()


def test_soporte_no_asocia_ni_ve_los_correos():
    t = make_tenant()
    member = make_member(t, roles=("OWNER",))
    c = staff_client(*make_staff(superuser=False))
    assert _add(c, tenant=t.pk, email="x@empresa-ficticia.test", role="ADMIN").status_code == 403
    assert member.email not in c.get(ADMIN + f"tenancy/tenant/{t.pk}/change/").content.decode()


def test_la_ficha_solo_muestra_administradores_de_esa_empresa():
    a, b = make_tenant(), make_tenant()
    owner, driver, other = make_member(a, roles=("OWNER",)), make_member(a, roles=("DRIVER",)), make_member(b, roles=("OWNER",))
    html = staff_client(*make_staff()).get(ADMIN + f"tenancy/tenant/{a.pk}/change/").content.decode()
    assert owner.email in html and driver.email not in html and other.email not in html


def test_el_enlace_de_activacion_solo_se_muestra_en_desarrollo(settings):
    t = make_tenant()
    c = staff_client(*make_staff())
    for debug in (False, True):
        settings.DEBUG = debug
        r = c.post(
            ADMIN + "accounts/invitation/add/", {"tenant": t.pk, "email": f"d{debug}@empresa-ficticia.test", "role": "ADMIN"}, follow=True
        )
        assert ("/app/invitacion/" in r.content.decode()) is debug


def test_la_cuenta_asociada_no_entra_a_la_consola():
    t = make_tenant()
    admin_user = make_member(t, roles=("ADMIN",))
    c = Client()
    c.force_login(admin_user)
    assert c.get(ADMIN).status_code in (302, 403)
