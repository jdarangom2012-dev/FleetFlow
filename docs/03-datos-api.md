# Modelo lógico y contrato API inicial
Versión 0.2 (2026-11-28). Detalle completo en `sprint-00/01-modelo-datos.md` y `sprint-00/03-contratos-api.md`.

Todas las entidades empresariales: UUID, tenant_id, created_at, updated_at, version, deleted_at cuando proceda (obligatorio en entidades sincronizables). FK coherentes con tenant mediante constraints compuestos `(tenant_id, id)`. Índices tenant+fecha/estado; dinero entero COP (BIGINT), cantidades NUMERIC, nunca float. Auditoría append-only con actor, acción, objeto, cambios redactados, request_id, timestamp. Las entidades de plataforma (Plan, Module, Subscription) no llevan datos operativos de empresa.

| Entidad | Campos específicos / relaciones |
|---|---|
| Tenant, TenantSettings | nombre, NIT opcional, timezone (el estado operativo se deriva de Subscription); alertas, intervalos GPS, ventana offline |
| User, Membership, MembershipRole, Invitation | email, is_staff (solo NautilusTech); user, tenant, status; role (uno o varios); email, rol, token_hash, expiry, used_at |
| **Plan, Module, PlanModule** | code, name, precio propuesto, status; code (CORE, GPS…); plan, module |
| **Subscription** | tenant (una vigente), plan, status PRUEBA/ACTIVA/SUSPENDIDA/CANCELADA, max_vehicles, starts_at, ends_at, suspended_at, suspension_reason, version |
| **SubscriptionChange** | subscription, campo, valor anterior, valor nuevo, actor, motivo, timestamp (append-only) |
| Vehicle | plate, type, capacity, odometer, status ACTIVO/TALLER/INACTIVO; ocupa licencia si no eliminado y ACTIVO/TALLER |
| Driver, Device | user, license_expiry; user, platform, last_seen, revoked_at |
| Customer, CostCenter, Tariff, Vendor | name, contact mínimo; code; unidad, valor, vigencia; nombre, NIT opcional |
| Service, Stop, Assignment | customer, schedule, fare, status; sequence, address, coordinates, status; driver, vehicle, interval (sin solapes) |
| Trip | service, start/end, odometer_start/end, status ABIERTO/CERRADO/CORREGIDO |
| Expense, ExpenseCategory, FuelDetail | trip nullable, vehicle, driver, category, amount, currency, status, occurred_at, vendor; code, requiere comprobante; quantity, unit, fuel_type, odometer |
| Attachment | entity, object_key, hash, mime, size, status |
| Advance, Settlement, SettlementLine | driver, amount, status; period, status, approved_by; expense unique por liquidación activa |
| CostAllocation | source, trip, amount, method |
| Inspection, InspectionItem, InspectionTemplate | vehicle, driver, template_version; result, severity, evidence |
| Document, MaintenancePlan, MaintenanceOrder, Incident | subject, type, expiry; every_km/days; due_date/km, cost, status; severity, trip, location |
| GPSPoint, LatestPosition, Geofence | tenant, device, trip, point, accuracy, captured_at; vehicle, point_id; polygon/radius |
| SyncEvent, ChangeLog | event_id, hash, result (incluye held); sequence, entity, version, operation |
| BillingEvent, Usage, Invoice | provider_id unique; metric, quantity; número, periodo, licencias facturadas, total |
| Notification, ShareToken, SupportAccessGrant, AuditEvent | recipient, read_at; service, hash, expiry, revoked_at; staff, tenant, granted_by, expiry; actor, actor_type, category, action |

Categorías de AuditEvent obligatorias: LICENSE (límite, vigencia), SUBSCRIPTION (plan, estado), PERMISSION (membresías y roles), ADMIN_ACCESS (login, logout, fallos y acciones en la consola), SUPPORT_ACCESS, DATA (cambios de negocio relevantes).

La consola de plataforma obtiene contadores por empresa (vehículos con licencia, usuarios activos, última sincronización) mediante una vista agregada de solo lectura, sin acceso a filas operativas.

## API
Auth POST /auth/login, /auth/mfa/verify, /refresh, /logout, /auth/invitations/{token}/accept; GET /me, /me/tenants (incluye roles, plan, módulos, estado de suscripción, licencias usadas/máximas). **No existe endpoint de registro público.** Tenant context `X-Tenant-ID` validated against membership. GET /tenant/subscription (solo lectura para la empresa). CRUD /vehicles (alta y reactivación sujetas a licencia, 409 `license_limit_reached`), /drivers, /customers, /services, /expenses, /advances, /settlements, /documents, /maintenance, /inspections, /incidents, /memberships, /invitations. POST /services/{id}/transition, /expenses/{id}/approve|reject|reverse, /settlements/{id}/close. GET /dashboard, /reports/{type}, /tracking/latest, /tracking/history; POST /tracking/batch, /sync/push, /attachments/init, /attachments/complete, /ai/extract; GET /sync/pull?cursor=..., /sync/bootstrap; POST /services/{id}/share; GET /public/tracking/{token}; billing webhooks signature + idempotency. WS /ws/fleet with short-lived auth. Operaciones de plataforma (crear empresa, plan, licencias, suspender) **solo en la consola Jazzmin**, no expuestas en la API pública. Pagination, limits, filters, ISO8601, RFC7807-style errors with code/field/request_id; 409 version conflict; 403 `module_not_in_plan` y `subscription_suspended`. No cross-tenant ID leakage (404). OpenAPI examples and exact schemas required before implementation of each module.
