from django.conf import settings
from django.db import models

from apps.core.ids import uuid7


class Category(models.TextChoices):
    LICENSE = "LICENSE", "Licencias"
    SUBSCRIPTION = "SUBSCRIPTION", "Suscripción"
    PERMISSION = "PERMISSION", "Permisos y roles"
    ADMIN_ACCESS = "ADMIN_ACCESS", "Acceso administrativo"
    SUPPORT_ACCESS = "SUPPORT_ACCESS", "Acceso de soporte"
    AUTH = "AUTH", "Autenticación"
    DATA = "DATA", "Datos de negocio"
    BILLING = "BILLING", "Comercial y cobros"


class Scope(models.TextChoices):
    PLATFORM = "PLATFORM", "Plataforma"
    TENANT = "TENANT", "Empresa"


class ActorType(models.TextChoices):
    STAFF = "STAFF", "Personal NautilusTech"
    USER = "USUARIO", "Usuario de empresa"
    SYSTEM = "SISTEMA", "Sistema"
    ANONYMOUS = "ANONIMO", "Anónimo"


class AuditEvent(models.Model):
    """Registro append-only: un trigger impide UPDATE y DELETE (ver migración)."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    tenant = models.ForeignKey("tenancy.Tenant", on_delete=models.PROTECT, null=True, blank=True, related_name="+", verbose_name="empresa")
    scope = models.CharField("alcance", max_length=10, choices=Scope.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    actor_label = models.CharField("actor", max_length=254, blank=True)
    actor_type = models.CharField(max_length=10, choices=ActorType.choices)
    category = models.CharField("categoría", max_length=16, choices=Category.choices)
    action = models.CharField("acción", max_length=80)
    object_type = models.CharField(max_length=60, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    changes = models.JSONField(
        "cambios", default=dict, blank=True, help_text="Valor anterior y nuevo. Nunca incluye contraseñas ni tokens."
    )
    reason = models.CharField("motivo", max_length=300, blank=True)
    request_id = models.CharField(max_length=64, blank=True)
    ip_hash = models.CharField(max_length=32, blank=True)
    at = models.DateTimeField("fecha", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "evento de auditoría"
        verbose_name_plural = "auditoría"
        ordering = ["-at"]
        indexes = [
            models.Index(fields=["tenant", "-at"], name="audit_tenant_at_idx"),
            models.Index(fields=["category", "-at"], name="audit_category_at_idx"),
        ]

    def __str__(self):
        return f"{self.get_category_display()} · {self.action}"
