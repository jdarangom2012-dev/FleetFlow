"""Vistas base de la API: identidad, empresa activa, plan y suscripción (orden de la matriz RBAC)."""

from uuid import UUID

from rest_framework import permissions
from rest_framework.exceptions import NotAuthenticated, PermissionDenied
from rest_framework.views import APIView

from apps.accounts.permissions import can, roles_in
from apps.core import context
from apps.core.errors import TenantAccessDenied
from apps.licensing import services as licensing


class UserAPIView(APIView):
    """Usuario de empresa autenticado (el personal NautilusTech no usa la API)."""

    permission_classes = [permissions.IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.user.is_staff:
            raise PermissionDenied("Las cuentas de NautilusTech no usan la API de empresas.")
        context.set_context(user_id=request.user.pk)


class TenantAPIView(UserAPIView):
    """Exige `X-Tenant-ID` con membresía activa y fija la empresa en el contexto de BD.

    Atributos de la subclase:
    - `action_perms`: {método HTTP: acción de la matriz}.
    - `required_module`: código de módulo del plan (None = CORE siempre incluido).
    - `write_methods`: métodos que exigen suscripción operativa.
    """

    action_perms: dict[str, str] = {}
    required_module: str | None = None
    write_methods = {"POST", "PUT", "PATCH", "DELETE"}
    allow_writes_when_suspended = False

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        raw = request.headers.get("X-Tenant-ID", "")
        try:
            tenant_id = str(UUID(raw))
        except ValueError:
            raise TenantAccessDenied(detail="Falta o no es válido el encabezado X-Tenant-ID.") from None
        roles = roles_in(request.user, tenant_id)
        if not roles:
            raise TenantAccessDenied()
        context.set_context(tenant_id=tenant_id, scope="tenant")
        request.tenant_id = tenant_id
        request.roles = roles
        if self.required_module:
            licensing.assert_module(tenant_id, self.required_module)
        if request.method in self.write_methods and not self.allow_writes_when_suspended:
            licensing.assert_operative(tenant_id)
        action = self.action_perms.get(request.method)
        if action is None or not can(roles, action):
            raise PermissionDenied("Tu rol no permite esta acción.")


def require_auth(request):
    if not request.user or not request.user.is_authenticated:
        raise NotAuthenticated()
