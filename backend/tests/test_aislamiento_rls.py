"""Aislamiento multiempresa en la base de datos (ADR-004, requisito 4 de CLAUDE.md)."""

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.utils import DatabaseError, InternalError, ProgrammingError

from apps.accounts.models import Invitation, Membership, MembershipRole, User
from apps.audit.models import AuditEvent
from apps.core import context
from apps.licensing.models import Subscription, SubscriptionChange

from .conftest import make_member, make_staff, make_tenant

pytestmark = pytest.mark.django_db

TENANT_TABLES = [
    "tenancy_tenant",
    "tenancy_tenantsettings",
    "accounts_membership",
    "accounts_membershiprole",
    "accounts_invitation",
    "accounts_supportaccessgrant",
    "licensing_subscription",
    "licensing_subscriptionchange",
    "audit_auditevent",
    "sync_device",
    "sync_syncevent",
    "sync_changelog",
    "incidents_incident",
    "fleet_costcenter",
    "fleet_vehicle",
    "fleet_driver",
    "fleet_customer",
    "dispatch_service",
    "dispatch_stop",
    "dispatch_assignment",
    "dispatch_trip",
    "dispatch_serviceevent",
    "inspections_inspectiontemplate",
    "inspections_inspection",
    "inspections_inspectionitem",
    "expenses_expensecategory",
    "expenses_vendor",
    "expenses_expense",
    "expenses_fueldetail",
    "expenses_attachment",
    "expenses_advance",
    "expenses_settlement",
    "expenses_settlementline",
    "licensing_modulewithdrawal",
    "billing_billingperiod",
    "billing_payment",
    "billing_usagerecord",
    "billing_promotionassignment",
    "billing_discountrule",
    "billing_discounttier",
    "billing_promotion",
    "tracking_gpspoint",
    "tracking_latestposition",
    "tracking_geofence",
    "tracking_geofencestate",
    "tracking_geofenceevent",
    "tracking_speedalert",
    "documents_document",
    "ai_aijob",
    "maintenance_maintenanceplan",
    "maintenance_maintenanceorder",
    "incidents_incidentupdate",
    "incidents_incidentphoto",
]


def scalar(sql, params=None):
    with connection.cursor() as cur:
        cur.execute(sql, params or [])
        return cur.fetchone()[0]


def test_rol_de_bd_no_es_superusuario_ni_salta_rls():
    assert scalar("SELECT rolsuper FROM pg_roles WHERE rolname = current_user") is False
    assert scalar("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user") is False


@pytest.mark.parametrize("table", TENANT_TABLES)
def test_rls_habilitada_y_forzada(table):
    row = None
    with connection.cursor() as cur:
        cur.execute("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", [table])
        row = cur.fetchone()
    assert row == (True, True), f"{table} sin RLS forzada"


def test_sin_contexto_no_se_ve_ninguna_fila(tenant_a, tenant_b):
    make_member(tenant_a)
    make_member(tenant_b)
    assert scalar("SELECT count(*) FROM accounts_membership") == 0
    assert scalar("SELECT count(*) FROM licensing_subscription") == 0
    assert scalar("SELECT count(*) FROM tenancy_tenant") == 0


def test_manager_sin_empresa_falla(tenant_a):
    with pytest.raises(context.TenantContextMissing):
        list(Membership.objects.all())


def test_empresa_a_solo_ve_lo_suyo_incluso_con_sql_directo(tenant_a, tenant_b):
    make_member(tenant_a)
    make_member(tenant_b)
    with context.tenant_context(tenant_a.id):
        assert scalar("SELECT count(*) FROM accounts_membership") == 1
        assert scalar("SELECT count(*) FROM accounts_membership WHERE tenant_id = %s", [str(tenant_b.id)]) == 0
        assert scalar("SELECT count(*) FROM tenancy_tenant") == 1
        assert scalar("SELECT count(*) FROM licensing_subscription") == 1
        assert Membership.objects.count() == 1
        assert not Membership.all_objects.filter(tenant_id=tenant_b.id).exists()


def test_no_se_puede_escribir_en_otra_empresa(tenant_a, tenant_b):
    user = User.objects.create_user(email="cruzado@empresa-ficticia.test", password="x" * 12)
    with context.tenant_context(tenant_a.id):
        with pytest.raises((ProgrammingError, DatabaseError)), transaction.atomic():
            Membership.all_objects.create(tenant_id=tenant_b.id, user=user)


def test_empresa_no_puede_modificar_su_suscripcion(tenant_a):
    with context.tenant_context(tenant_a.id):
        sub = Subscription.objects.get(tenant=tenant_a)
        updated = Subscription.objects.filter(pk=sub.pk).update(max_vehicles=999)
        assert updated == 0
    with context.system_context():
        assert Subscription.objects.get(pk=sub.pk).max_vehicles == 25


def test_consola_no_ve_datos_operativos_de_empresas(tenant_a):
    make_member(tenant_a)
    with context.platform_context():
        assert scalar("SELECT count(*) FROM accounts_membership") == 0
        assert scalar("SELECT count(*) FROM tenancy_tenant") >= 1
        assert scalar("SELECT count(*) FROM licensing_subscription") >= 1
        usage = scalar("SELECT active_users FROM ff_platform_tenant_usage() WHERE tenant_id = %s", [str(tenant_a.id)])
        assert usage == 1


def test_indicadores_de_plataforma_no_disponibles_para_empresas(tenant_a):
    with context.tenant_context(tenant_a.id):
        with pytest.raises((InternalError, ProgrammingError, DatabaseError)), transaction.atomic():
            scalar("SELECT count(*) FROM ff_platform_tenant_usage()")


def _assert_immutable(model, pk, **changes):
    """Sin política UPDATE/DELETE la RLS filtra la fila (0 afectadas); si una política futura
    la dejara pasar, el trigger append-only lanza error. En ambos casos el registro no cambia."""
    for op in ("update", "delete"):
        try:
            with transaction.atomic():
                qs = model.objects.filter(pk=pk)
                affected = qs.update(**changes) if op == "update" else qs.delete()[0]
            assert affected == 0
        except (InternalError, ProgrammingError, DatabaseError):
            pass
    assert model.objects.filter(pk=pk).exists()
    field, value = next(iter(changes.items()))
    assert getattr(model.objects.get(pk=pk), field) != value


def test_auditoria_es_solo_insercion(tenant_a):
    with context.system_context(tenant_id=tenant_a.id):
        ev = AuditEvent.objects.create(tenant=tenant_a, scope="TENANT", actor_type="SISTEMA", category="DATA", action="prueba")
        _assert_immutable(AuditEvent, ev.pk, action="alterada")


def test_historial_de_suscripcion_es_solo_insercion(tenant_a):
    with context.system_context():
        sub = Subscription.objects.get(tenant=tenant_a)
        ch = SubscriptionChange.objects.create(subscription=sub, tenant=tenant_a, field="x", reason="prueba")
        _assert_immutable(SubscriptionChange, ch.pk, reason="alterado")


def test_staff_no_puede_tener_membresias(tenant_a):
    staff, _ = make_staff()
    with context.system_context(tenant_id=tenant_a.id):
        with pytest.raises((IntegrityError, DatabaseError)), transaction.atomic():
            Membership.all_objects.create(tenant=tenant_a, user=staff)


def test_usuario_de_empresa_no_puede_volverse_staff(tenant_a):
    user = make_member(tenant_a, roles=("OWNER",))
    user.is_staff = True
    with pytest.raises((IntegrityError, DatabaseError)), transaction.atomic():
        user.save()


def test_rol_no_puede_apuntar_a_membresia_de_otra_empresa(tenant_a, tenant_b):
    user = make_member(tenant_a)
    with context.system_context():
        m = Membership.all_objects.get(user=user)
        with pytest.raises((IntegrityError, DatabaseError)), transaction.atomic():
            MembershipRole.all_objects.create(tenant=tenant_b, membership=m, role="ADMIN")


def test_invitacion_visible_solo_con_su_hash(tenant_a):
    from apps.accounts import services

    owner = make_member(tenant_a, roles=("OWNER",))
    with context.tenant_context(tenant_a.id, user_id=owner.pk):
        inv, raw = services.create_invitation(
            tenant_id=tenant_a.id, email="nuevo@empresa-ficticia.test", roles=["DRIVER"], invited_by=owner
        )
    assert scalar("SELECT count(*) FROM accounts_invitation") == 0
    found = services.find_invitation(raw)
    assert found is not None and found.pk == inv.pk
    assert services.find_invitation("token-que-no-existe") is None
    assert Invitation.all_objects.filter(pk=inv.pk).count() == 0  # fuera de contexto, invisible


def test_otra_empresa_creada_no_hereda_datos():
    a = make_tenant()
    b = make_tenant()
    make_member(a, roles=("OWNER",))
    with context.tenant_context(b.id):
        assert Membership.objects.count() == 0
