# Sprint 00 — Modelo de datos propuesto (ERD lógico)

Estado: **propuesta para aprobación** · v0.2 (2026-11-28): incorpora licenciamiento, planes/módulos, superadministración y no registro público. Base: `docs/03-datos-api.md`, ampliado con los vacíos detectados en `00-informe-hallazgos.md`.

## 1. Convenciones obligatorias

- **PK**: `id UUID` (v7 recomendado por orden temporal; generado en cliente para entidades creadas offline).
- **Multiempresa**: toda tabla empresarial tiene `tenant_id UUID NOT NULL`, `UNIQUE (tenant_id, id)` y FK compuestas `(tenant_id, <fk>_id) → <tabla>(tenant_id, id)`. Así la base de datos impide relacionar registros de empresas distintas.
- **Columnas comunes**: `created_at`, `updated_at` (timestamptz, UTC), `created_by`, `updated_by`, `version INT` (concurrencia optimista; 409 si no coincide), `deleted_at` (soft delete en todo lo sincronizable).
- **Dinero**: `BIGINT` en pesos COP + `currency CHAR(3) DEFAULT 'COP'`. Nunca float. Cantidades: `NUMERIC(12,3)`.
- **Fechas**: instantes en UTC; `occurred_at` es la hora original del hecho (dispositivo), `received_at` la del servidor. Zona de presentación desde `Tenant.timezone`.
- **Índices base**: `(tenant_id, status)`, `(tenant_id, occurred_at DESC)`, `(tenant_id, updated_at)` para pull.
- **Auditoría**: `AuditEvent` append-only (sin UPDATE/DELETE por permisos de BD).
- **RLS** (defensa adicional): política `tenant_id = current_setting('app.tenant_id')::uuid` en tablas empresariales (ADR-004).

## 2. Diagrama (resumen)

```mermaid
erDiagram
  User ||--o{ Membership : tiene
  Tenant ||--o{ Membership : agrupa
  Membership ||--o{ MembershipRole : roles
  Tenant ||--|| TenantSettings : config
  Tenant ||--o{ Vehicle : posee
  Tenant ||--o{ Driver : emplea
  User ||--o| Driver : "es (opcional)"
  Driver ||--o{ Device : usa
  Tenant ||--o{ Customer : atiende
  Customer ||--o{ Service : solicita
  Service ||--o{ Stop : paradas
  Service ||--o{ Assignment : asigna
  Assignment }o--|| Driver : conductor
  Assignment }o--|| Vehicle : vehiculo
  Service ||--o{ Trip : ejecuta
  Trip ||--o{ Expense : "gastos (opcional)"
  Expense ||--o| FuelDetail : combustible
  Expense ||--o{ Attachment : evidencias
  Driver ||--o{ Advance : anticipos
  Settlement ||--o{ SettlementLine : lineas
  SettlementLine }o--o| Expense : gasto
  SettlementLine }o--o| Advance : anticipo
  Vehicle ||--o{ Inspection : inspecciones
  Inspection ||--o{ InspectionItem : items
  Vehicle ||--o{ MaintenanceOrder : mantenimientos
  Trip ||--o{ GPSPoint : puntos
  Vehicle ||--o| LatestPosition : ultima
  Tenant ||--o{ Subscription : suscripcion
  Plan ||--o{ PlanModule : incluye
  Module ||--o{ PlanModule : "esta en"
  Plan ||--o{ Subscription : "contratado en"
  Subscription ||--o{ SubscriptionChange : historial
  Tenant ||--o{ Invitation : invitaciones
```

## 3. Entidades por módulo

### tenancy / accounts
| Entidad | Campos clave | Reglas |
|---|---|---|
| Tenant | id, name, nit?, timezone (America/Bogota), created_by (staff) | Sin `tenant_id` (es la raíz). **Solo el Superadministrador lo crea** (consola). El estado operativo se deriva de `Subscription.status` |
| TenantSettings | tenant_id, doc_alert_days [30,15,7], gps_moving_s 30, gps_stopped_s 120, offline_login_hours 72, gps_retention_days 90, audio_retention_days 7, receipt_required_over (COP), cost_allocation_method (KM/SERVICIO) | 1:1 con Tenant |
| User | id, email único, password (Argon2), mfa_secret cifrado, is_staff, is_superuser, last_login | Global. `is_staff`/`is_superuser` solo para personal NautilusTech; trigger impide que un staff tenga membresías y que un usuario con membresía sea staff |
| Invitation | tenant_id, email, roles[], token_hash, expires_at (72 h), used_at, invited_by, kind (OWNER_INICIAL/USUARIO) | Única vía de alta de usuarios; token de un solo uso; `OWNER_INICIAL` solo la crea staff |
| Membership | tenant_id, user_id, status (INVITADA/ACTIVA/SUSPENDIDA), invited_by | `UNIQUE(tenant_id,user_id)` |
| MembershipRole | membership_id, role (OWNER/ADMIN/DISPATCHER/FINANCE/DRIVER/AUDITOR) | varios roles por membresía |
| SupportAccessGrant | tenant_id, staff_user_id, granted_by, reason, starts_at, expires_at, revoked_at, scope (LECTURA) | Soporte sin acceso por defecto; todo uso auditado |
| Device | tenant_id, user_id, platform, app_version, push_token?, last_seen_at, last_sync_at, revoked_at | |

### fleet
| Entidad | Campos clave | Reglas |
|---|---|---|
| Vehicle | plate, type, capacity, odometer_km, status (ACTIVO/TALLER/INACTIVO), cost_center_id? | `UNIQUE(tenant_id, upper(plate)) WHERE deleted_at IS NULL`. **Ocupa licencia** si `deleted_at IS NULL AND status IN ('ACTIVO','TALLER')`. Trigger `enforce_vehicle_license` bloquea la fila de `Subscription` y rechaza si se supera `max_vehicles`. No sincronizable desde el dispositivo |
| Driver | user_id?, full_name, document_last4, phone, license_category, license_expiry, status | Sin documento completo salvo necesidad legal |
| Customer | name, contact_name, phone, email, nit? | contacto mínimo |
| CostCenter | code, name | `UNIQUE(tenant_id, code)` |
| Tariff | customer_id?, name, unit (SERVICIO/KM/HORA), amount_cop, valid_from, valid_to | |
| Vendor | name, nit?, category_hint | Proveedores de gasto |

### dispatch
| Entidad | Campos clave | Reglas |
|---|---|---|
| Service | customer_id, reference, scheduled_start, scheduled_end, passengers_count, fare_cop, tariff_id?, status, cancel_reason | Estados PRD: BORRADOR→PROGRAMADO→ASIGNADO→EN_CAMINO→RECOGIDO→FINALIZADO; CANCELADO desde cualquiera previo a FINALIZADO con motivo |
| Stop | service_id, sequence, kind (RECOGIDA/DESTINO/PARADA), address, location geography(Point), status (PENDIENTE/LLEGADO/COMPLETADO/OMITIDO), arrived_at | `UNIQUE(service_id, sequence)` |
| Assignment | service_id, driver_id, vehicle_id, period tstzrange, status (VIGENTE/REEMPLAZADA) | **Exclusion constraint** (btree_gist) sin solapes por conductor y por vehículo entre asignaciones vigentes |
| Trip | service_id, assignment_id, kind (SERVICIO/VACIO/RETORNO), started_at, ended_at, odometer_start, odometer_end, gps_distance_km, status (ABIERTO/CERRADO/CORREGIDO) | `odometer_end >= odometer_start`; no cerrar sin odómetro final ni con inspección crítica abierta |
| ShareToken | service_id, token_hash, expires_at, revoked_at | Solo hash; token visible una vez |

### expenses
| Entidad | Campos clave | Reglas |
|---|---|---|
| ExpenseCategory | code (COMBUSTIBLE, PEAJE, ALIMENTACION, PARQUEADERO, HOSPEDAJE, LAVADO, LUBRICANTES, REPUESTOS, OTROS), name, requires_receipt | Base sembrada + propias de la empresa |
| Expense | vehicle_id, driver_id, trip_id?, category_id, vendor_id?, amount_cop >0, occurred_at, status, reject_reason, reversal_of_id?, notes, source (MANUAL/VOZ/OCR), ai_confidence? | Estados BORRADOR(local)/PENDIENTE/APROBADO/RECHAZADO/ANULADO; aprobado inmutable → reverso + reemplazo |
| FuelDetail | expense_id (1:1), fuel_type, quantity, unit (GAL/L), odometer_km, full_tank | |
| Attachment | owner_type, owner_id, object_key, sha256, mime, size, status (PENDIENTE/SUBIDO/VERIFICADO/RECHAZADO) | Evidencia sincronizada solo con `VERIFICADO` |
| Advance | driver_id, amount_cop, delivered_at, status (ENTREGADO/EN_LIQUIDACION/LIQUIDADO/ANULADO) | No es costo |
| Settlement | driver_id, period_start, period_end, status (ABIERTA/EN_REVISION/CERRADA/ANULADA), approved_by, closed_at, balance_cop | balance = anticipos − gastos aprobados |
| SettlementLine | settlement_id, expense_id?, advance_id?, amount_cop | `UNIQUE(expense_id) WHERE settlement activa` |
| CostAllocation | source_type, source_id, trip_id, amount_cop, method (KM/SERVICIO/MANUAL) | suma = costo fuente (sin doble conteo) |

### maintenance / documents / incidents
| Entidad | Campos clave |
|---|---|
| InspectionTemplate / TemplateItem | name, version, items (code, label, critical_if_fail) |
| Inspection / InspectionItem | vehicle_id, driver_id, trip_id?, template_version, result; item_code, ok, severity, note, attachment_ids; resolution_by/at |
| Document | subject_type (VEHICULO/CONDUCTOR), subject_id, type (SOAT/RTM/LICENCIA/OTRO), number, expires_at |
| MaintenancePlan / MaintenanceOrder | vehicle_id, every_km, every_days; due_date, due_km, cost_cop, status (PROGRAMADA/EN_CURSO/CERRADA/CANCELADA), vehicle_unavailable |
| Incident | trip_id?, vehicle_id, type, severity, location, description, status |

### tracking
| Entidad | Campos clave | Reglas |
|---|---|---|
| GPSPoint | id (UUID cliente), device_id, trip_id, vehicle_id, location geography(Point), accuracy_m, speed, heading, captured_at, received_at, low_accuracy | Particionado mensual por `captured_at`; índice GiST; idempotente por id |
| LatestPosition | vehicle_id PK compuesta, point_id, captured_at | Actualizar solo si `captured_at` es más reciente |
| Geofence / GeofenceEvent | name, polygon o center+radius; vehicle_id, kind ENTRADA/SALIDA, at | Histéresis y deduplicación |

### sync
| Entidad | Campos clave | Reglas |
|---|---|---|
| SyncEvent | tenant_id, event_id, device_id, actor_id, entity, entity_id, operation, base_version, schema_version, occurred_at, payload, payload_hash, result (ACKED/HELD/CONFLICT/REJECTED), result_body, applied_at? | `UNIQUE(tenant_id, event_id)`; mismo id con hash distinto → rejected; `HELD` guarda el payload íntegro mientras la empresa está suspendida y se aplica al reactivar |
| ChangeLog | tenant_id, seq BIGSERIAL, entity, entity_id, version, operation (UPSERT/DELETE), changed_at | Cursor opaco = (tenant, seq) firmado; base de pull y tombstones |

### licensing (plataforma; gestionado solo desde la consola Jazzmin)
| Entidad | Campos clave | Reglas |
|---|---|---|
| Module | code (CORE, INSPECTIONS, DOCUMENTS, REPORTS, GPS, GEOFENCES, MAINTENANCE, PASSENGER_LINK, VOICE, OCR, ASSISTANT), name, description | Catálogo sembrado por migración |
| Plan | code (ESENCIAL/PROFESIONAL/INTELIGENTE), name, price_per_vehicle_cop, min_monthly_cop, ai_quota, status (ACTIVO/RETIRADO) | Valores **pendientes de validación** |
| PlanModule | plan_id, module_id | `UNIQUE(plan_id, module_id)` |
| Subscription | tenant_id, plan_id, status (PRUEBA/ACTIVA/SUSPENDIDA/CANCELADA), max_vehicles INT ≥ 0, starts_at, ends_at?, suspended_at?, suspension_reason?, version | **Una vigente por empresa**: `UNIQUE(tenant_id) WHERE status <> 'CANCELADA'`. Solo staff la modifica. Fila bloqueada (`FOR UPDATE`) en cada alta/reactivación de vehículo |
| SubscriptionChange | subscription_id, field, old_value, new_value, reason (obligatorio), actor_id, at | Append-only; se genera en la misma transacción que el cambio |

### billing / ai / audit / notifications
| Entidad | Campos clave |
|---|---|
| BillingEvent / UsageRecord / Invoice | provider_event_id único; metric, quantity; número, periodo, licencias facturadas (= `max_vehicles` del periodo), total |
| AIJob | kind (STT/OCR/EXTRACT), input_attachment_id, provider, status, output_json, confidence, cost_usd, expires_at |
| AuditEvent | tenant_id?, actor_id, actor_type (STAFF/USUARIO/SISTEMA/DISPOSITIVO), category (LICENSE/SUBSCRIPTION/PERMISSION/ADMIN_ACCESS/SUPPORT_ACCESS/DATA), action, object_type, object_id, changes_redacted (antes/después), reason?, request_id, ip_hash, at |
| Notification | recipient_id, kind, payload, read_at |

Vista `platform_tenant_usage` (solo lectura, rol de BD de la consola): tenant_id, vehículos que ocupan licencia, usuarios activos, dispositivos activos, última sincronización. Sin filas operativas.

## 4. Base móvil (SQLite)

Misma forma de tablas que el servidor, filtrada por empresa/usuario, más: `outbox(event_id, entity, entity_id, operation, base_version, payload, schema_version, status pending|sending|acked|held|retry|conflict|dead_letter, attempts, next_attempt_at, last_error)`, `sync_state(tenant_id, cursor, last_pull_at, last_push_at)`, `local_files(path, sha256, upload_status)`. Una base por (usuario, empresa) para aislar al cambiar de empresa. Tabla `entitlements(plan_code, modules, subscription_status, max_vehicles, vehicles_used, fetched_at)` desde bootstrap/pull para ocultar módulos no contratados; es informativa, el servidor siempre decide. Escritura de entidad + outbox en la misma transacción.
