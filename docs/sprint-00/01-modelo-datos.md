# Sprint 00 — Modelo de datos propuesto (ERD lógico)

Estado: **propuesta para aprobación** · v0.3 (2026-11-29): integra el modelo comercial de `06-modelo-comercial-licenciamiento.md` (ADR-024) · v0.2 (2026-11-28): incorpora licenciamiento, planes/módulos, superadministración y no registro público. Base: `docs/03-datos-api.md`, ampliado con los vacíos detectados en `00-informe-hallazgos.md`.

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
  Plan ||--o{ PlanPrice : precios
  Subscription ||--o{ SubscriptionChange : historial
  Subscription ||--o{ BillingPeriod : periodos
  BillingPeriod ||--o{ Payment : pagos
  DiscountRule |o--o{ BillingPeriod : aplica
  Promotion |o--o{ BillingPeriod : aplica
  Tenant ||--o{ UsageRecord : consumo
  Tenant ||--o{ Invitation : invitaciones
```

## 3. Entidades por módulo

### tenancy / accounts
| Entidad | Campos clave | Reglas |
|---|---|---|
| Tenant | id, name, nit?, timezone (America/Bogota), created_by (staff) | Sin `tenant_id` (es la raíz). **Solo el Superadministrador lo crea** (consola). El estado operativo se deriva de `Subscription.status` |
| TenantSettings | tenant_id, doc_alert_days [30,15,7], gps_moving_s 30, gps_stopped_s 120, offline_login_hours 72, gps_retention_days 90, audio_retention_days 7, receipt_required_over (COP), cost_allocation_method (KM/SERVICIO, implementado en el Sprint 06) | 1:1 con Tenant |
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
| CostAllocation (no es tabla: se calcula al consultar, ADR-025) | source_type, source_id, trip_id, amount_cop, method (KM/SERVICIO/MANUAL) | suma = costo fuente (sin doble conteo) |

### maintenance / documents / incidents
| Entidad | Campos clave |
|---|---|
| InspectionTemplate / TemplateItem | name, version, items (code, label, critical_if_fail) |
| Inspection / InspectionItem | vehicle_id, driver_id, trip_id?, template_version, result; item_code, ok, severity, note, attachment_ids; resolution_by/at |
| Document | vehicle_id o driver_id (exactamente uno), type (SOAT/RTM/TARJETA/POLIZA/LICENCIA/OTRO), name, number, expires_at, status (VIGENTE/REEMPLAZADO/ANULADO), replaces_id?, archivo con SHA-256 |
| MaintenancePlan / MaintenanceOrder | vehicle_id, name, every_km?, every_days?, last_km, last_date; plan_id?, incident_id?, kind, due_date?, cost_cop?, odometer_km, status (PROGRAMADA/EN_CURSO/CERRADA/CANCELADA), vehicle_unavailable, put_in_workshop |
| Incident / IncidentUpdate / IncidentPhoto | service_id?, vehicle_id?, type, severity, ubicación, description, status, closed_at?; historial de gestión; hasta 5 fotos. `TenantSettings.emergency_name/phone`. Tablas móviles `documents` e `incident_photos` |

### tracking
| Entidad | Campos clave | Reglas |
|---|---|---|
| GPSPoint | id (UUID cliente), device_id, trip_id, vehicle_id, location geography(Point), accuracy_m, speed, heading, captured_at, received_at, low_accuracy | Particionado mensual por `captured_at`; índice GiST; idempotente por id |
| LatestPosition | vehicle_id PK compuesta, point_id, captured_at | Actualizar solo si `captured_at` es más reciente |
| Geofence / GeofenceState / GeofenceEvent | name, polígono o centro y radio (50 m a 50 km), speed_limit_kmh?; inside, pending; kind ENTRADA/SALIDA, at | Histéresis de dos puntos; evento único por geocerca, vehículo, tipo y hora |
| SpeedAlert | vehicle_id, driver_id, trip_id, geofence_id?, limit_kmh, max_kmh, started_at, ended_at? | Una abierta por vehículo; se cierra al terminar el viaje. Informativa |

Implementado en el Sprint 07. `TenantSettings.speed_limit_kmh` (80 por defecto, opcional). Tabla móvil `gps_points`.

### sync
| Entidad | Campos clave | Reglas |
|---|---|---|
| SyncEvent | tenant_id, event_id, device_id, actor_id, entity, entity_id, operation, base_version, schema_version, occurred_at, payload, payload_hash, result (ACKED/HELD/CONFLICT/REJECTED), result_body, applied_at? | `UNIQUE(tenant_id, event_id)`; mismo id con hash distinto → rejected; `HELD` guarda el payload íntegro mientras la empresa está suspendida y se aplica al reactivar |
| ChangeLog | tenant_id, seq BIGSERIAL, entity, entity_id, version, operation (UPSERT/DELETE), changed_at | Cursor opaco = (tenant, seq) firmado; base de pull y tombstones |

### licensing (plataforma; gestionado solo desde la consola Jazzmin) — v0.3, ADR-024
Fuente comercial: `docs/06-modelo-comercial-licenciamiento.md`. Las tarifas, el reparto de funcionalidades, las cuotas, los descuentos y las promociones son **datos editables en la consola**, nunca constantes del código. El código solo define qué módulos existen (cada uno necesita su implementación) y cómo se verifican.

Mapeo con los nombres del documento 06 (no se duplican entidades): Company → `Tenant` · Feature → `Module` · PlanFeature → `PlanModule` · SubscriptionHistory → `SubscriptionChange` · AuditLog → `AuditEvent` · VehicleLicense → no es tabla: `Subscription.max_vehicles` + conteo transaccional (ADR-014) + auditoría de estados del vehículo.

| Entidad | Campos clave | Reglas |
|---|---|---|
| Module | code, name, description, help_text (qué plan la habilita) | Catálogo: CORE, INSPECTIONS, DOCUMENTS, MAINTENANCE, REPORTS, SETTLEMENTS, REPORTS_ADVANCED, GPS, GEOFENCES, PASSENGER_LINK, VOICE, OCR, ASSISTANT, ANOMALIES, SMART_REPORTS. Sembrado por migración idempotente |
| Plan | code (ESENCIAL/PROFESIONAL/INTELIGENTE), name ("Esencial", "Profesional", "Inteligente AI"), status (ACTIVO/RETIRADO), sort_order, trial_days (30), grace_days | Retirar un plan no toca las suscripciones existentes; solo deja de ofrecerse. Sin mínimo mensual por empresa (el documento 06 prohíbe cobrar por empresa) |
| **PlanPrice** (nuevo) | plan_id, price_per_vehicle_cop BIGINT, valid_from, valid_to?, created_by, reason | Versionado: nunca se edita una versión usada; cambiar el precio crea otra. Vigencias sin solape por plan (exclusion constraint). Siembra: 15.000 / 30.000 / 50.000 COP (fecha de inicio a confirmar) |
| PlanModule | plan_id, module_id | `UNIQUE(plan_id, module_id)`. Esencial: CORE, INSPECTIONS, DOCUMENTS, MAINTENANCE, REPORTS. Profesional: Esencial + SETTLEMENTS, REPORTS_ADVANCED, GPS, GEOFENCES, PASSENGER_LINK. Inteligente AI: Profesional + VOICE, OCR, ASSISTANT, ANOMALIES, SMART_REPORTS |
| Subscription | tenant_id, plan_id, status (PRUEBA/ACTIVA/PENDIENTE_PAGO/VENCIDA/SUSPENDIDA/CANCELADA), max_vehicles ≥ 0, unit_price_cop (precio pactado), price_source (LISTA/ESPECIAL), starts_at, ends_at?, trial_ends_at?, grace_days (copia del plan, editable), renews_automatically, suspended_at?, suspension_reason?, version | Una vigente por empresa: `UNIQUE(tenant_id) WHERE status <> 'CANCELADA'`. Solo staff la modifica, con motivo. Fila bloqueada (`FOR UPDATE`) en cada alta o reactivación de vehículo. Un único plan por empresa; los planes mixtos se dejan para el futuro |
| SubscriptionChange | subscription_id, field, old_value, new_value, reason (obligatorio), actor_id, at | Append-only, en la misma transacción que el cambio (plan, precio, cupo, estado, vigencia, descuento) |
| **DiscountRule** (nuevo) | name, kind (VOLUMEN/PERSONALIZADO), min_vehicles, max_vehicles?, percent NUMERIC(5,2), scope (TODOS/PLAN/EMPRESA), plan_id?, tenant_id?, valid_from, valid_to?, priority, stackable=false, active=false, approved_by? | **Inactivas por defecto**: no se aplican hasta su aprobación (doc 06 §8). Se aplica a lo sumo un descuento por periodo, el de mayor prioridad. Regla de tramos: ver el informe v0.3 §4 |
| **Promotion** (nuevo) | code, description, kind (MESES_GRATIS/PORCENTAJE/PRECIO_FIJO), value, plans[], valid_from, valid_to, max_uses?, active=false | Solo la asigna el superadministrador a una suscripción; no hay cupones públicos (no existe autorregistro) |
| **BillingPeriod** (nuevo) | subscription_id, tenant_id, period_start, period_end, plan_code, unit_price_cop, vehicles_billed (= max_vehicles al emitir), gross_cop, discount_rule_id?, promotion_id?, discount_cop, net_cop (antes de impuestos), status (EMITIDO/PAGADO/PARCIAL/ANULADO), due_date, issued_at | **Copia inmutable** de las condiciones (precio, cupo, descuento). `UNIQUE(subscription_id, period_start)`: no hay doble cobro. Es un estado de cuenta interno, **no factura electrónica DIAN** |
| **Payment** (nuevo) | billing_period_id, amount_cop, paid_at, method (TRANSFERENCIA/CONSIGNACION/EFECTIVO/OTRO), reference, receipt_attachment?, registered_by, note, voided_at?, void_reason? | Registro administrativo manual. Se anula con motivo y nunca se borra. Idempotencia por `(billing_period_id, reference)` |
| **UsageQuota** (nuevo) | plan_id o subscription_id, metric (IA_VOZ_MIN, IA_OCR_PAGINAS, IA_ASISTENTE_CONSULTAS, MAPAS_CARGAS, RUTAS_SOLICITUDES), limit_per_vehicle?, limit_total?, period (MES), on_exceed (BLOQUEAR/AVISAR) | Valores **pendientes de dimensionamiento**. Se configuran en la consola |
| **UsageRecord** (nuevo) | tenant_id, metric, quantity, estimated_cost_cop, provider, ref_type, ref_id, at | Append-only e idempotente por `(ref_type, ref_id, metric)`. Alimenta las cuotas y el dashboard comercial |

Cálculo mensual antes de impuestos (doc 06 §5): `bruto = vehicles_billed × unit_price_cop`; `descuento = round_half_up(bruto × percent / 100)` en pesos; `neto = bruto − descuento`. Ejemplo: 20 × 30.000 = 600.000; con 5 %, 570.000. Impuestos (IVA), prorrateo y facturación electrónica: **pendientes de validación**.

Estados de suscripción y transiciones:

| Desde → hasta | Quién | Cuándo |
|---|---|---|
| PRUEBA → ACTIVA | Superadministrador | Conversión: se fija el precio y empieza a cobrarse |
| PRUEBA → VENCIDA | Sistema (tarea diaria) | Termina `trial_ends_at` sin conversión |
| ACTIVA → PENDIENTE_PAGO | Sistema | Un periodo emitido llega a `due_date` sin pagarse |
| PENDIENTE_PAGO → ACTIVA | Sistema, al registrar el pago | Pago total del periodo |
| PENDIENTE_PAGO → VENCIDA | Sistema | Se cumple el periodo de gracia sin pago |
| VENCIDA → ACTIVA | Superadministrador o pago registrado | Los eventos `held` se aplican al reactivar (ADR-016) |
| Cualquiera (menos CANCELADA) → SUSPENDIDA | Superadministrador, con motivo | Decisión administrativa |
| SUSPENDIDA → estado anterior | Superadministrador, con motivo | Reactivación |
| Cualquiera → CANCELADA | Superadministrador, con motivo | Se inicia el periodo contractual de retención y entrega; nunca hay borrado inmediato |

### billing / ai / audit / notifications
| Entidad | Campos clave |
|---|---|
| (billing) | Ver `BillingPeriod`, `Payment`, `UsageQuota` y `UsageRecord` en *licensing*. `BillingEvent` (webhooks de pasarela) queda para cuando se autorice una pasarela colombiana |
| AIJob (Sprint 09) | created_by, kind (VOZ/OCR), status, captured_at, archivo con SHA-256, provider, seconds, text, result, error_code, attempts, expense_id? único. Tabla móvil `ai_drafts` |
| AuditEvent | tenant_id?, actor_id, actor_type (STAFF/USUARIO/SISTEMA/DISPOSITIVO), category (LICENSE/SUBSCRIPTION/PERMISSION/ADMIN_ACCESS/SUPPORT_ACCESS/DATA), action, object_type, object_id, changes_redacted (antes/después), reason?, request_id, ip_hash, at |
| Notification | recipient_id, kind, payload, read_at |

Vista `platform_tenant_usage` (solo lectura, rol de BD de la consola): tenant_id, vehículos que ocupan licencia, usuarios activos, dispositivos activos, última sincronización. Sin filas operativas.

## 4. Base móvil (SQLite)

Misma forma de tablas que el servidor, filtrada por empresa/usuario, más: `outbox(event_id, entity, entity_id, operation, base_version, payload, schema_version, status pending|sending|acked|held|retry|conflict|dead_letter, attempts, next_attempt_at, last_error)`, `sync_state(tenant_id, cursor, last_pull_at, last_push_at)`, `local_files(path, sha256, upload_status)`. Una base por (usuario, empresa) para aislar al cambiar de empresa. Tabla `entitlements(plan_code, plan_name, modules, quotas, subscription_status, max_vehicles, vehicles_used, fetched_at)` desde bootstrap/pull para ocultar módulos no contratados. Es informativa y vale 72 h desde `fetched_at` (la misma ventana del acceso offline); el servidor siempre decide (ADR-024). Escritura de entidad + outbox en la misma transacción.
