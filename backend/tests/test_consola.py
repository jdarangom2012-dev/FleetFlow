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
