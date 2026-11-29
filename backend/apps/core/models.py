"""Bases de modelo multiempresa (ADR-004, capa 2: managers que exigen empresa)."""

from django.db import models

from . import context
from .ids import uuid7


class TenantQuerySet(models.QuerySet):
    def for_tenant(self, tenant_id):
        return self.filter(tenant_id=tenant_id)


class TenantManager(models.Manager.from_queryset(TenantQuerySet)):
    """Filtra siempre por la empresa activa. Sin empresa activa falla (salvo alcance system/platform)."""

    def get_queryset(self):
        qs = super().get_queryset()
        ctx = context.current()
        if ctx.tenant_id:
            return qs.filter(tenant_id=ctx.tenant_id)
        if ctx.scope in ("system", "platform"):
            return qs  # la RLS sigue limitando lo visible en alcance platform
        raise context.TenantContextMissing(f"{self.model.__name__}: consulta sin empresa activa. Usa tenant_context().")


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TenantScopedModel(TimestampedModel):
    """Entidad empresarial: UUID, empresa, versión para concurrencia optimista."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.PROTECT, related_name="+", db_index=True)
    version = models.PositiveIntegerField(default=1)

    objects = TenantManager()
    all_objects = models.Manager()  # noqa: DJ012 - uso explícito en tareas de sistema

    class Meta:
        abstract = True
        base_manager_name = "all_objects"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            self.version = (self.version or 0) + 1
        elif not self.tenant_id and context.current_tenant_id():
            self.tenant_id = context.current_tenant_id()
        super().save(*args, **kwargs)
