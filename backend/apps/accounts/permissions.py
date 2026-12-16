"""Matriz RBAC (docs/sprint-00/02-matriz-rbac.md) para los recursos del Sprint 01.

Denegar por defecto: una acción que no está en `MATRIX` no la puede hacer nadie.
"""

from __future__ import annotations

from .models import Membership, MembershipRole, MembershipStatus, Role

R = Role
MATRIX: dict[str, set[str]] = {
    "tenant.view": {R.OWNER, R.ADMIN, R.AUDITOR},
    "tenant.edit": {R.OWNER},
    "tenant_settings.edit": {R.OWNER},
    "subscription.view": {R.OWNER, R.ADMIN, R.FINANCE, R.AUDITOR},
    "subscription.request_change": {R.OWNER},
    "billing.view": {R.OWNER, R.FINANCE, R.AUDITOR},  # estado de cuenta con NautilusTech
    "users.view": {R.OWNER, R.ADMIN},
    "users.invite": {R.OWNER, R.ADMIN},
    "users.change_roles": {R.OWNER, R.ADMIN},
    "users.suspend": {R.OWNER, R.ADMIN},
    "support_access.view": {R.OWNER, R.AUDITOR},
    "support_access.grant": {R.OWNER},
    "audit.view": {R.OWNER, R.AUDITOR},
    # Novedades (matriz: reportar OW/AD/DI/CO; gestionar y ver todas OW/AD/DI, Auditor solo ver)
    "incident.report": {R.OWNER, R.ADMIN, R.DISPATCHER, R.DRIVER},
    "incident.view_all": {R.OWNER, R.ADMIN, R.DISPATCHER, R.AUDITOR},
    "incident.manage": {R.OWNER, R.ADMIN, R.DISPATCHER},
    # Documentos y mantenimiento (Sprint 08)
    "documents.view": {R.OWNER, R.ADMIN, R.DISPATCHER, R.AUDITOR},
    "documents.manage": {R.OWNER, R.ADMIN},
    "maintenance.view": {R.OWNER, R.ADMIN, R.DISPATCHER, R.FINANCE, R.AUDITOR},
    "maintenance.costs": {R.OWNER, R.ADMIN, R.FINANCE, R.AUDITOR},
    "maintenance.manage": {R.OWNER, R.ADMIN},
    # Voz y lectura de facturas (Sprint 09): solo el conductor, sus propios gastos
    "ai.capture": {R.DRIVER},
    # Dispositivos y sincronización
    "sync.use": {R.OWNER, R.ADMIN, R.DISPATCHER, R.FINANCE, R.DRIVER, R.AUDITOR},
    "devices.view": {R.OWNER, R.ADMIN, R.AUDITOR},
    "devices.revoke": {R.OWNER, R.ADMIN},
    # Flota (Sprint 03): matriz RBAC "Vehículos", "Conductores", "Clientes, centros de costo"
    "fleet.view": {R.OWNER, R.ADMIN, R.DISPATCHER, R.FINANCE, R.AUDITOR},
    "vehicles.manage": {R.OWNER, R.ADMIN},  # alta/reactivación consumen licencia
    "drivers.manage": {R.OWNER, R.ADMIN},
    "customers.manage": {R.OWNER, R.ADMIN},
    # Servicios
    "services.view": {R.OWNER, R.ADMIN, R.DISPATCHER, R.AUDITOR},
    "services.manage": {R.OWNER, R.ADMIN, R.DISPATCHER},  # asignar, reasignar, cancelar
    # Juan, 10-dic-2026: solo el Administrador (y el Dueño) agenda servicios y maneja tarifa y facturado.
    "services.schedule": {R.OWNER, R.ADMIN},  # crear y programar, también a fecha futura
    "services.billing": {R.OWNER, R.ADMIN},  # ver y cambiar tarifa y «facturado sí/no»
    "trip.correct_odometer": {R.OWNER, R.ADMIN},
    # Inspecciones
    "inspection.record": {R.DRIVER},
    "inspection.view": {R.OWNER, R.ADMIN, R.DISPATCHER, R.AUDITOR},
    "inspection.resolve": {R.OWNER, R.ADMIN},
    # Gastos, anticipos y liquidaciones (Sprint 04, matriz RBAC)
    "expenses.create": {R.DRIVER, R.ADMIN, R.FINANCE},  # el conductor solo los suyos
    "expenses.view_all": {R.OWNER, R.ADMIN, R.FINANCE, R.AUDITOR},
    # Pedido de Juan (16-dic-2026): el Administrador también aprueba, rechaza y reversa gastos (nunca los propios).
    "expenses.approve": {R.OWNER, R.ADMIN, R.FINANCE},
    "expenses.void": {R.OWNER, R.ADMIN, R.FINANCE},
    # Base de conductores (Juan, 16-dic-2026): el Administrador también entrega y anula bases.
    "advances.manage": {R.OWNER, R.ADMIN, R.FINANCE},
    "advances.view_all": {R.OWNER, R.ADMIN, R.FINANCE, R.AUDITOR},
    "settlements.prepare": {R.OWNER, R.FINANCE},
    "settlements.close": {R.OWNER, R.FINANCE},
    "settlements.view_all": {R.OWNER, R.FINANCE, R.AUDITOR},
    # Rastreo (Sprint 07)
    "tracking.view": {R.OWNER, R.ADMIN, R.DISPATCHER, R.AUDITOR},
    "tracking.send": {R.DRIVER},  # solo posiciones de sus propios viajes
    "geofences.manage": {R.OWNER, R.ADMIN, R.DISPATCHER},
    # Dashboard y reportes (Sprint 06)
    "reports.dashboard": {R.OWNER, R.ADMIN, R.DISPATCHER, R.FINANCE, R.AUDITOR},
    "reports.operational": {R.OWNER, R.ADMIN, R.DISPATCHER, R.FINANCE, R.AUDITOR},
    "reports.financial": {R.OWNER, R.FINANCE, R.AUDITOR},
    "reports.financial_if_enabled": {R.ADMIN},  # solo si el Dueño lo activa en Ajustes
    "reports.export": {R.OWNER, R.ADMIN, R.DISPATCHER, R.FINANCE, R.AUDITOR},
}
# Solo el superadministrador de NautilusTech nombra, quita o reactiva Dueños y Administradores (Juan, 2026-11-30).
PLATFORM_ONLY_ROLES = {R.OWNER, R.ADMIN}


def can(roles: set[str], action: str) -> bool:
    allowed = MATRIX.get(action)
    return bool(allowed and roles & allowed)


def roles_in(user, tenant_id) -> set[str]:
    """Roles activos del usuario en la empresa (vacío si no hay membresía activa)."""
    if not user or not user.is_authenticated or user.is_staff:
        return set()
    membership = Membership.all_objects.filter(user_id=user.pk, tenant_id=tenant_id, status=MembershipStatus.ACTIVE).only("id").first()
    if membership is None:
        return set()
    return set(MembershipRole.all_objects.filter(membership_id=membership.id).values_list("role", flat=True))


def assignable_roles(actor_roles: set[str]) -> set[str]:
    return set(Role.values) - PLATFORM_ONLY_ROLES if actor_roles & {R.OWNER, R.ADMIN} else set()
