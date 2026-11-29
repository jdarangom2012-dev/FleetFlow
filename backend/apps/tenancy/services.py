from django.db import transaction

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core import context

from .models import Tenant, TenantSettings


@transaction.atomic
def create_tenant(*, name: str, nit: str | None, timezone: str, actor, request=None) -> Tenant:
    """Solo el Superadministrador (consola) crea empresas: no hay alta pública (requisito 8)."""
    if actor is None or not actor.is_superuser:
        raise PermissionError("Solo el Superadministrador puede crear empresas.")
    with context.system_context():
        tenant = Tenant.objects.create(name=name.strip(), nit=(nit or "").strip() or None, timezone=timezone, created_by=actor)
        TenantSettings.objects.create(tenant=tenant)
        audit.record(
            category=Category.SUBSCRIPTION,
            action="Empresa creada",
            request=request,
            actor=actor,
            tenant_id=tenant.id,
            scope=Scope.PLATFORM,
            obj=tenant,
            changes={"nombre": tenant.name, "nit": tenant.nit or ""},
        )
    return tenant
