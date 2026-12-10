# Sprint 00 — Contratos API base (v1)

Estado: **propuesta** · v0.2 (2026-11-28): licencias, planes, suspensión, invitaciones. Esqueleto OpenAPI en `openapi-base.yaml`. Según `03-datos-api.md`, cada módulo debe tener esquemas exactos y ejemplos aprobados **antes** de implementarse; aquí se fijan las convenciones y los contratos transversales (auth, errores, sync).

## 1. Convenciones

- Base: `/api/v1`. JSON UTF-8. Fechas ISO 8601 con zona (`2026-11-28T15:04:05Z`). Dinero en enteros COP (`"amount_cop": 120000`).
- **Contexto de empresa**: encabezado `X-Tenant-ID` obligatorio en todo endpoint empresarial; el servidor valida membresía activa. Un ID de otra empresa responde **404** (no 403) para no revelar existencia.
- **Autenticación**: móvil `Authorization: Bearer <access>` (vida 15 min) + refresh rotativo (detección de reutilización revoca la familia). Web: sesión Django + CSRF (ADR-005).
- **Concurrencia**: `version` en cada recurso; `PATCH` requiere `If-Match: <version>` o campo `version`; desajuste → **409** `version_conflict` con la versión del servidor.
- **Idempotencia**: `POST` de creación acepta `Idempotency-Key` (UUID) o `id` generado por el cliente.
- **Paginación**: cursor (`?cursor=…&limit=50`, máx. 200) → `{ "results": [], "next": "…" }`. Filtros explícitos por recurso; orden `?ordering=`.
- **Límites**: 429 con `Retry-After`.
- **Errores** (estilo RFC 7807):

```json
{
  "type": "https://fleetflow.example/errors/validation",
  "title": "Datos inválidos",
  "status": 422,
  "code": "validation_error",
  "errors": [{ "field": "odometer_end", "code": "lt_start", "message": "El odómetro final debe ser mayor o igual al inicial." }],
  "request_id": "01JF…"
}
```

Códigos: 400 malformado · 401 no autenticado · 403 sin permiso · 404 inexistente u otra empresa · 409 conflicto de versión/estado · 422 validación · 429 límite · 5xx servidor.

Códigos de negocio de licenciamiento y plan (campo `code`):

| HTTP | code | Cuándo | Ayuda mostrada |
|---|---|---|---|
| 409 | `license_limit_reached` | Alta o reactivación de vehículo sin cupo | "Tu empresa usa 25 de 25 licencias. Inactiva un vehículo o solicita más licencias a NautilusTech." (incluye `used`, `max`) |
| 403 | `module_not_in_plan` | Operación de un módulo no incluido | "Esta función no está incluida en tu plan." (incluye `module`) |
| 403 | `subscription_suspended` | Escritura con suscripción suspendida | "La suscripción está suspendida: puedes consultar y exportar; tus datos se conservan." |
| 403 | `subscription_expired` | Fuera de vigencia | Igual a suspendida |
| 422 | `not_syncable_offline` | Entidad que consume licencia enviada por `/sync/push` | "Los vehículos se registran en línea desde el panel." |

**Alcance de la API**: la API **no expone** operaciones de plataforma (crear empresa, plan, licencias, estado de suscripción). Estas solo existen en la consola Django Admin + Jazzmin. **No hay endpoint de registro público** (`/auth/register`, `/signup` → 404).

## 2. Catálogo de endpoints

| Grupo | Endpoints |
|---|---|
| Auth | `POST /auth/login` · `POST /auth/mfa/verify` · `POST /auth/refresh` · `POST /auth/logout` · `POST /auth/password/forgot` · `POST /auth/password/reset` · `POST /auth/password/temporary` (primer ingreso con contraseña temporal: `change_token` de la respuesta 403 `password_change_required` + `new_password`; devuelve la sesión o pide MFA) · `GET /auth/invitations/{token}` · `POST /auth/invitations/{token}/accept` · `GET /me` · `GET /me/tenants` (roles, plan, módulos, estado de suscripción, licencias usadas/máximas) |
| Empresa | `GET/PATCH /tenant` · `GET/PATCH /tenant/settings` · `GET /tenant/subscription` (solo lectura) · `POST /tenant/subscription/change-requests` (solicitud a NautilusTech, no modifica) · `GET/POST /memberships` · `PATCH/DELETE /memberships/{id}` · `GET/POST /invitations` · `POST /invitations/{id}/revoke` · `GET/POST /support-access` · `POST /support-access/{id}/revoke` |
| Dispositivos | `POST /devices/register` · `GET /devices` · `POST /devices/{id}/revoke` |
| Vehículos | CRUD `/vehicles` (POST y reactivación sujetas a licencia) · `POST /vehicles/{id}/activate` · `POST /vehicles/{id}/deactivate` · `GET /vehicles/license-usage` → `{used, max, available}` |
| Maestros (CRUD) | `/drivers` · `/customers` · `/cost-centers` · `/tariffs` · `/vendors` · `/expense-categories` · `/inspection-templates` |
| Servicios | CRUD `/services` (`GET ?from=AAAA-MM-DD&to=AAAA-MM-DD`, días en hora de Colombia; `POST` solo Dueño/Administrador; `fare_cop` e `invoiced` solo aparecen para Dueño/Administrador) · `PATCH /services/{id}/billing` `{fare_cop, invoiced}` (solo Dueño/Administrador, auditado) · `POST /services/{id}/transition` · `POST /services/{id}/assign` · `GET/POST /services/{id}/stops` · `POST /services/{id}/share` · `POST /share-tokens/{id}/revoke` |
| Viajes | `GET /trips` · `GET /trips/{id}` · `POST /trips/{id}/odometer-correction` |
| Gastos | CRUD `/expenses` (sin DELETE de aprobados) · `POST /expenses/{id}/submit\|approve\|reject\|reverse\|void` · `GET /expenses/duplicates` |
| Anticipos / liquidaciones | CRUD `/advances` · `POST /advances/{id}/void` · CRUD `/settlements` · `POST /settlements/{id}/submit\|close\|void` |
| Operación | CRUD `/documents` · `/maintenance-plans` · `/maintenance-orders` · `/inspections` · `POST /inspections/{id}/resolve` · CRUD `/incidents` |
| Tracking | `POST /tracking/batch` · `GET /tracking/latest` · `GET /tracking/history?vehicle=&from=&to=` · CRUD `/geofences` · `GET /geofence-events` |
| Archivos | Implementado en Sprint 04 (ADR-023): `POST /attachments` multipart verificado por el backend · `GET /attachments/{id}` con permiso. Ver §7 |
| IA | `POST /ai/extract` (asíncrono → `AIJob`) · `GET /ai/jobs/{id}` · `POST /assistant/query` (herramientas predefinidas, solo lectura) |
| Reportes | `GET /dashboard?from=&to=&vehicle=` · `GET /reports/{type}` · `POST /exports` → job · `GET /exports/{id}` |
| Sync | `GET /sync/bootstrap` · `POST /sync/push` · `GET /sync/pull?cursor=` |
| Público | `GET /public/tracking/{token}` (sin auth, rate limit, sin historial) |
| Billing | `GET /billing/subscription` · `GET /billing/invoices` · `POST /billing/webhooks/{provider}` (firma + idempotencia por `provider_event_id`) |
| Tiempo real | `WS /ws/fleet?ticket=` (ticket de un solo uso 60 s, ligado a tenant y usuario) |
| Salud | `GET /health/live` · `GET /health/ready` (sin auth, sin datos) |

## 3. Contrato de sincronización (transversal, obligatorio)

### `POST /sync/push`
Request (máx. 100 eventos; GPS va por `/tracking/batch`):
```json
{
  "device_id": "0193…",
  "events": [{
    "event_id": "0193a…",
    "entity": "expense",
    "entity_id": "0193b…",
    "operation": "create",
    "base_version": null,
    "schema_version": 1,
    "occurred_at": "2026-11-28T14:02:11Z",
    "payload": { "vehicle_id": "…", "category": "COMBUSTIBLE", "amount_cop": 120000 }
  }]
}
```
Response 200 (resultado por evento; un error no bloquea los demás):
```json
{
  "results": [
    { "event_id": "0193a…", "status": "acked", "entity_version": 1 },
    { "event_id": "0193c…", "status": "conflict", "server_version": 4, "server_record": { } },
    { "event_id": "0193d…", "status": "rejected", "code": "permission_denied" },
    { "event_id": "0193e…", "status": "retry", "code": "dependency_missing", "retry_after_s": 30 },
    { "event_id": "0193f…", "status": "held", "code": "subscription_suspended" }
  ]
}
```
Reglas: `UNIQUE(tenant_id, event_id)`; reenvío con mismo hash devuelve el resultado guardado; mismo id con hash distinto → `rejected/payload_mismatch`; ACK solo tras commit; gastos/anticipos/liquidaciones nunca last-write-wins. `held`: el servidor guardó el evento íntegro pero no lo aplicó porque la suscripción está suspendida; el dispositivo conserva su copia marcada como retenida y el pull posterior informa cuando se aplica. Eventos de un módulo no incluido en el plan: aceptados si `occurred_at` es anterior al cambio de plan; si no, `rejected/module_not_in_plan` y quedan visibles en el centro de sincronización (no se borran). Entidad `vehicle` → `rejected/not_syncable_offline`.

`GET /sync/bootstrap` y `GET /sync/pull` incluyen un bloque `entitlements`:
```json
{ "entitlements": { "plan": "PROFESIONAL", "modules": ["CORE","INSPECTIONS","DOCUMENTS","REPORTS","GPS","GEOFENCES","MAINTENANCE","PASSENGER_LINK"],
  "subscription_status": "ACTIVA", "licenses": { "used": 18, "max": 25 } } }
```

## 3b. Alta de vehículo con licencia (`POST /vehicles`)
```json
{ "id": "0193…", "plate": "ABC123", "type": "VAN", "capacity": 15, "status": "ACTIVO" }
```
201 → vehículo creado (`license_usage` actualizado en la respuesta). 409 `license_limit_reached`:
```json
{ "type": "https://fleetflow.example/errors/license-limit", "title": "Límite de licencias alcanzado", "status": 409,
  "code": "license_limit_reached", "used": 25, "max": 25, "request_id": "01JF…" }
```
Idempotente por `id`: repetir la misma solicitud devuelve el vehículo ya creado sin consumir otro cupo.

### `GET /sync/pull?cursor=…&limit=500`
```json
{ "changes": [{ "entity": "service", "id": "…", "version": 7, "op": "upsert", "data": { } },
              { "entity": "expense", "id": "…", "version": 3, "op": "delete" }],
  "cursor": "opaco-firmado", "has_more": true }
```
El cliente aplica cambios y guarda el cursor en la misma transacción SQLite.

### `GET /sync/bootstrap`
Snapshot paginado consistente (mismo `snapshot_cursor` en todas las páginas); al terminar, el cliente continúa con `pull` desde ese cursor. No borra outbox.

### `POST /tracking/batch`
Hasta 500 puntos con `id` UUID del cliente; idempotente por id; coordenadas inválidas se descartan con motivo; respuesta `{accepted, duplicated, rejected[]}`.

## 4. Transiciones de servicio (`POST /services/{id}/transition`)
```json
{ "to": "EN_CAMINO", "version": 5, "occurred_at": "…", "odometer_km": 45230, "reason": null }
```
Matriz válida: BORRADOR→PROGRAMADO; PROGRAMADO→ASIGNADO (vía `/assign`); ASIGNADO→EN_CAMINO (requiere inspección sin crítico abierto); EN_CAMINO→RECOGIDO; RECOGIDO→FINALIZADO (requiere odómetro final ≥ inicial); cualquiera salvo FINALIZADO→CANCELADO (motivo obligatorio). Otras → 409 `invalid_transition`.

## 5. Operaciones de la consola de superadministración (no API)
Implementadas como `ModelAdmin` y acciones de Django Admin + Jazzmin; cada una en transacción, con motivo obligatorio, `SubscriptionChange` y `AuditEvent` (categoría LICENSE, SUBSCRIPTION o ADMIN_ACCESS).

| Operación | Validaciones | Efecto |
|---|---|---|
| Crear empresa | nombre obligatorio, NIT único si se informa, zona horaria | Tenant + TenantSettings por defecto + Subscription en PRUEBA o ACTIVA |
| Asignar / cambiar plan | plan ACTIVO | Módulos nuevos efectivos de inmediato; datos de módulos retirados quedan en lectura |
| Fijar máximo de vehículos | entero ≥ 0; si es menor que el uso actual, confirmación explícita | No altera vehículos; bloquea altas hasta estar bajo el límite |
| Modificar vigencia | `ends_at` > `starts_at` | Al vencer, tarea diaria pasa a SUSPENDIDA con motivo "vencimiento" |
| Suspender | motivo obligatorio; confirmación con resumen de impacto | Solo lectura; sync `held`; no borra nada |
| Reactivar | suscripción vigente | Aplica eventos `held` en orden mediante tarea Celery |
| Cancelar | confirmación doble | Inicia retención contractual; no borra |
| Invitar Dueño inicial | email válido, sin cuenta staff con ese email | Invitation OWNER_INICIAL, correo con enlace de un solo uso |

## 6. Sincronización implementada (Sprint 02)
| Endpoint | Uso |
|---|---|
| `POST /devices/register` | Registra el dispositivo; es idempotente por `id` (UUID que genera el teléfono). `409 device_conflict` si el `id` es de otra persona; `403 device_revoked` si el dispositivo fue revocado |
| `GET /devices` · `POST /devices/{id}/revoke` | Lista y revocación (Dueño y Administrador; el Auditor solo ve) |
| `POST /sync/push` | `{device_id, pending_count, events[≤100]}` → `{results[]}` con `acked`, `held`, `conflict` o `rejected`. Códigos: `payload_mismatch`, `validation_error`, `permission_denied`, `not_found`, `not_syncable_offline`, `module_not_in_plan`, `malformed_event`, `version_conflict` |
| `POST /sync/results` | `{event_ids[]}` → estado actual de los eventos ya enviados. Los retenidos aplicados al reactivar la empresa vuelven con `was_held: true` |
| `GET /sync/pull?cursor=&limit=` | Cambios con `seq`, `op` (`upsert`/`delete`) y `data`, más `cursor`, `has_more` y `entitlements`. Un cursor alterado o de otra empresa → `400 invalid_cursor` (el teléfono rehace el bootstrap sin borrar su outbox) |
| `GET /sync/bootstrap?page=` | Descarga paginada; el `cursor` final se fija en la primera página |

Entidad piloto `incident`, con estos campos de `payload`: `type` (MECANICA, ACCIDENTE, VIA, PASAJERO, OTRA), `severity` (BAJA, MEDIA, ALTA, CRITICA), `description` (3–1000 caracteres), `occurred_at` (máximo 24 h en el futuro), `latitude`/`longitude` opcionales y siempre juntas. Solo quien la reportó la edita o borra mientras está ABIERTA, y debe enviar `base_version`.

## 7. Gastos, anticipos y comprobantes implementados (Sprint 04)
El teléfono crea y edita gastos por sincronización. La aprobación, el rechazo, la anulación, los anticipos y las liquidaciones se gestionan en el panel web (`/app/gastos/`, `/app/anticipos/`, `/app/liquidaciones/`), no en la API pública.

| Elemento | Contrato |
|---|---|
| Entidad sync `expense` (create) | `payload`: `vehicle_id`, `service_id?`, `category` (código), `amount_cop` (entero > 0, máximo 50.000.000), `occurred_at` (máximo 24 h en el futuro), `vendor_name?`, `notes?` y `fuel` (obligatorio solo para COMBUSTIBLE): `{fuel_type: ACPM\|GASOLINA\|EXTRA\|GNV, quantity: decimal(3) > 0, unit: GAL\|L, odometer_km, full_tank}` |
| Entidad sync `expense` (update) | Solo propios y en PENDIENTE, con `base_version` obligatorio. Si la versión no coincide o el gasto ya no es editable → `conflict` con `server_record`. En dinero nunca gana la última escritura |
| Entidad sync `advance` | Solo lectura (pull/bootstrap): `id`, `amount_cop`, `delivered_at`, `status` |
| Registro `expense` (pull) | Campos del payload más `status` (PENDIENTE, APROBADO, RECHAZADO, ANULADO), `status_reason`, `possible_duplicate`, `receipts`, `vehicle_plate` y `version` |
| `POST /attachments` | Multipart: `attachment_id` (UUID del teléfono), `expense_id`, `sha256`, `file`. Respuesta `201` con `{id, sha256, mime, size, status}`; reenviar el mismo id o el mismo hash devuelve el adjunto existente sin duplicarlo (idempotente). Errores: `413 file_too_large` (más de 10 MB), `415 unsupported_file` (la firma no es JPEG, PNG ni PDF), `422 empty_file`, `422 checksum_mismatch`, `404` si el gasto no es visible. Permiso `sync.use` y, salvo `expenses.view_all`, solo gastos propios |
| `GET /attachments/{id}` | Descarga el archivo a través del backend con su tipo MIME real. `404` si es de otra empresa o de otro conductor |

## 8. Modelo comercial y entitlements (ADR-024; implementado en el Sprint 05)
Fuente: `docs/06-modelo-comercial-licenciamiento.md`. **La administración comercial no se expone en la API pública**: planes, precios, descuentos, promociones, cuotas, periodos de cobro y pagos se gestionan solo en la consola Jazzmin. La API entrega a la empresa lo que necesita para operar y consultar.

| Elemento | Contrato |
|---|---|
| `entitlements` (en `GET /me/tenants`, `GET /sync/bootstrap` y `GET /sync/pull`) | `{plan: "PROFESIONAL", plan_name: "Profesional", modules: ["CORE", …], quotas: {IA_OCR_PAGINAS: {limit: 200, used: 35, period: "2026-12"}}, subscription_status: "PENDIENTE_PAGO", grace_ends_at: "2026-12-10", licenses: {used: 18, max: 25}, fetched_at}`. Es informativo: el servidor valida en cada operación. El móvil lo considera vigente 72 h |
| `GET /tenant/subscription` | Solo lectura (Dueño, Administrador, Financiero, Auditor). Los `entitlements` más `unit_price_cop` y `monthly_estimate: {vehicles, gross_cop, discount_cop, net_cop, benefit, before_taxes}` |
| `GET /tenant/billing-periods` | Dueño, Financiero y Auditor. Estado de cuenta interno: periodos (bruto, descuento, neto, estado, vencimiento) y pagos registrados. No es factura electrónica |
| `POST /tenant/subscription/change-requests` | Solo Dueño. `{message}` → `202`. No modifica nada: crea una solicitud que NautilusTech atiende en la consola, auditada |
| Errores nuevos | `403 subscription_expired` (prueba terminada o gracia cumplida: solo lectura y exportación, sync `held`) · `429 quota_exceeded` con `{metric, limit, used, resets_at}` (la captura manual sigue disponible) · `403 module_not_in_plan` ahora incluye `{module, available_in: ["PROFESIONAL", "INTELIGENTE"]}` para que la ayuda diga qué plan lo habilita |
| Sync de un módulo retirado | Evento con `occurred_at` anterior al cambio de plan → se aplica. Evento posterior → `held` con `code: module_not_in_plan`. La fecha la pone el teléfono, así que lo "anterior" solo se acepta hasta 72 h después del retiro; después también queda `held`. Un módulo que la empresa nunca tuvo → `rejected` |
| Registro de consumo | Cada llamada a IA o a servicios de mapas facturables escribe `UsageRecord` en la misma transacción que su resultado; es idempotente por la referencia del trabajo |

## 9. Dashboard y reportes implementados (Sprint 06)
Sustituye lo propuesto en el catálogo: no existe `POST /exports`; el Excel se descarga desde el panel.

| Endpoint | Contrato |
|---|---|
| `GET /dashboard?from=&to=` | Módulo REPORTS. `operational` para Dueño, Administrador, Despachador, Financiero y Auditor. `financial` (ingreso, costo, margen, `margin_pct` nulo sin ingreso, cobertura y avisos) solo para quien ve dinero |
| `GET /reports/{type}?from=&to=&vehicle=&driver=&status=` | `vehiculos`, `viajes`, `gastos`, `servicios` (REPORTS); `clientes`, `rutas`, `comparativo` (REPORTS_ADVANCED). Responde `columns`, `rows`, `totals`, `notes` y `reconciliation`. Cada reporte acepta solo sus filtros |
| Errores | `422 invalid_date`, `invalid_period`, `period_too_long` (más de un año), `invalid_filter`, `too_many_rows` (más de 20.000); `403 module_not_in_plan`; `404` si el reporte no existe |

## 10. Rastreo implementado (Sprint 07)
| Endpoint | Contrato |
|---|---|
| `POST /tracking/batch` | Conductor, módulo GPS. `{device_id, points: [{id, service_id, lat, lon, accuracy, speed_kmh, heading, captured_at}]}`, máximo 500. Responde `{accepted, duplicated, rejected: [{id, code}], retry: [id]}`. El teléfono borra todo menos `retry` |
| Códigos por punto | `malformed`, `invalid_date`, `future_date`, `too_old`, `invalid_coordinates`, `not_assigned`, `outside_trip` |
| `GET /tracking/latest` · `GET /tracking/history?vehicle=&from=&to=` | Dueño, Administrador, Despachador y Auditor. Historial de hasta 2 días, auditado |
| `POST /tracking/ws-ticket` · `WS /ws/fleet?ticket=` | Ticket de un uso, 60 s. Mensajes `snapshot` y `position`; cierre 4403 (sin permiso) y 4001 (renovar) |
| `GET /geofences` | Geocercas de la empresa. Se crean y editan en el panel |
| `entitlements.gps` | `{moving_seconds, stopped_seconds}` en `pull` y `bootstrap` |

Cambios frente a la propuesta: no hay CRUD público de geocercas ni `GET /geofence-events`; se usan desde el panel.

## 11. Documentos, mantenimiento e incidentes (Sprint 08)
| Endpoint | Contrato |
|---|---|
| `GET /documents` · `GET /maintenance-plans` | Lectura con su estado (`VENCIDO`, `POR_VENCER`, `AL_DIA`). Se gestionan en el panel |
| `POST /incidents/photos` | Multipart `{photo_id, incident_id, sha256, file}`. Quien reportó o quien gestiona. `415 unsupported_file`, `422 checksum_mismatch`, `too_many_photos` |
| `GET /incidents/photos/{id}` | Quien reportó o quien ve todos |
| Sync `incident` | Acepta `service_id` de un servicio propio; el vehículo se toma de la asignación |
| Sync `document` | Solo lectura, del propio conductor. `service.vehicle.documents` trae los del vehículo |
| `entitlements` | `doc_alert_days` y `emergency: {name, phone}` |

Cambios frente a la propuesta: no hay CRUD público de documentos, planes ni órdenes.

## 12. Voz y lectura de facturas (Sprint 09)
| Endpoint | Contrato |
|---|---|
| `POST /ai/jobs` | Conductor; módulo VOICE u OCR. Multipart `{job_id, kind: VOZ\|OCR, sha256, captured_at, consent, file}`. Idempotente por `job_id`. 202. Audio hasta 5 MB y 90 s; foto JPEG o PNG |
| `GET /ai/jobs/{id}` · `POST /ai/jobs/{id}/discard` | Solo el autor (404 para los demás). Estados PENDIENTE, PROCESANDO, LISTO, FALLIDO, SIN_CUOTA, CONFIRMADO, DESCARTADO |
| `result` | `{amount_cop?, amount_options, category?, category_options, vendor_name, date?, fuel?, missing, warnings}` |
| Errores | `consent_required`, `unsupported_file`, `checksum_mismatch`, `file_too_large`, `too_many_jobs`, `module_not_in_plan` |
| Sync `expense` | `ai_job_id` opcional al crear; respuesta con `source` (MANUAL, VOZ, OCR) |

Sustituye a `POST /ai/extract`.
