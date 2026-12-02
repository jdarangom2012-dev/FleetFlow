# Arquitectura técnica
Versión 0.3 (2026-11-29). Integra el modelo comercial de `06-modelo-comercial-licenciamiento.md` (ADR-024). Versión 0.2 (2026-11-28): superadministración Jazzmin, licenciamiento y módulos por plan.

Monolito modular Django + DRF, PostgreSQL/PostGIS, Channels/Redis para eventos, Celery para tareas, almacenamiento S3 compatible o Azure Blob privado. Mobile React Native/Expo TypeScript, expo-sqlite, expo-location, task-manager, NetInfo, SecureStore, cámara/audio; development build físico para GPS background. Mapas: Google Maps Platform como proveedor inicial, detrás de una capa de abstracción cartográfica que permite migrar a MapLibre/OpenStreetMap (ADR-018). Versiones fijadas en la tabla siguiente; Django 5.2 LTS aprobado por compatibilidad con django-jazzmin (ADR-002). Linux Docker Compose inicialmente, Nginx TLS, ambientes de desarrollo, pruebas y producción separados. Evaluar Traccar mediante ADR, no duplicar motores sin necesidad. No microservicios inicialmente.

## Stack tecnológico obligatorio (CLAUDE.md)
No se sustituye ninguna tecnología sin autorización de Juan. Versiones verificadas en Sprint 00 y fijadas en `sprint-00/08-versiones.md` (lockfiles obligatorios).

| Capa | Tecnología | Versión fijada (2026-11-29) |
|---|---|---|
| Backend | Python, Django, Django REST Framework | Python 3.12 · Django 5.2 LTS · DRF 3.18 |
| Superadministración | Django Admin + django-jazzmin | Jazzmin 3.0.5 |
| Frontend empresarial | Django Templates, HTML5, Tailwind CSS, HTMX | Tailwind 4.x (CLI standalone vía django-tailwind-cli, sin Node en producción) · HTMX 2.0 (servido localmente) |
| App móvil | React Native, Expo, TypeScript | Expo SDK 58 (RN 0.88, React 19.3) · TypeScript según plantilla de Expo |
| BD nube | PostgreSQL + PostGIS | PostgreSQL 16 + PostGIS 3 (imagen `postgis/postgis`) |
| BD móvil | SQLite | expo-sqlite (SDK 58) |
| Offline-first | Transactional Outbox, sync bidireccional automática, idempotencia | Implementación propia (ADR-006) |
| Conectividad | NetInfo | @react-native-community/netinfo 12 |
| GPS | Expo Location + Expo TaskManager | SDK 58 |
| Mapas | **Google Maps Platform** (autorizado por Juan, ADR-018) detrás de `MapProvider` / `FleetMap` / `Geocoder` / `RouteProvider`; MapLibre + OSM como destino de migración | Maps JavaScript API (`@googlemaps/js-api-loader` 2.x) · Maps SDK Android/iOS vía `react-native-maps` 1.29 (versión que fije `npx expo install`) |
| Tiempo real | Django Channels + WebSockets | Channels 4.3 · channels-redis · Daphne |
| Asíncrono | Celery + Redis | Celery 5.7 · Redis 7 |
| Seguridad móvil | Expo SecureStore | SDK 58 |
| IA | Adaptadores independientes STT, OCR, LLM | Interfaces propias (ADR-009) |
| Archivos | Azure Blob Storage o compatible S3 | django-storages · SeaweedFS en desarrollo (ADR-023); carga verificada por el backend |
| Documentación API | OpenAPI | drf-spectacular |
| Infraestructura | Linux, Docker Compose, Nginx | Compose v2 |
| Control de versiones | Git | Repositorio local (sin remoto hasta autorización) |
| Pruebas backend | pytest + pytest-django | pytest 9 · pytest-django 4.14 |
| Pruebas móviles | Jest + React Native Testing Library | jest-expo SDK 58 · RNTL 14 |
| Pruebas web E2E | Playwright | @playwright/test 1.65 |

**Restricciones obligatorias**: monolito modular; sin microservicios inicialmente; no sustituir tecnologías sin autorización; versiones estables y compatibles verificadas en Sprint 00 y fijadas (lockfiles con hashes); ambientes independientes de **desarrollo, pruebas y producción** (configuración por variables de entorno, bases y credenciales separadas); priorizar código abierto; **no contratar servicios externos de pago sin autorización** (proveedores de mapas, IA, push, EAS, Apple Developer y hosting quedan pendientes de autorización); toda decisión arquitectónica con ADR; compatibilidad Android e iOS; Tailwind CSS como tecnología principal de diseño web, alimentada por los tokens oficiales de `propuestas-diseno/paleta/tokens.css`.

## Tres superficies, un backend
| Superficie | Tecnología | Usuarios | Ruta propuesta |
|---|---|---|---|
| Consola de superadministración | Django Admin + django-jazzmin, marca FleetFlow AI | Solo personal NautilusTech (`is_staff`) | Prefijo configurable por entorno, por defecto `/nt-admin/` |
| Panel empresarial | Django templates + Tailwind + HTMX | Usuarios de empresa | `/app/` |
| API móvil e integraciones | DRF | App móvil, webhooks | `/api/v1/` |

Reglas:
- Los usuarios de empresa siempre tienen `is_staff=False` y `is_superuser=False` (validación en modelo y restricción en BD). El Django Admin rechaza a cualquier no-staff; el panel empresarial rechaza a cualquier usuario sin membresía activa en la empresa seleccionada. Una cuenta de staff no puede tener membresías de empresa (identidades separadas).
- La consola **solo registra modelos de plataforma**: Tenant, configuración básica, Plan, PlanPrice, Module, Subscription, DiscountRule, Promotion, BillingPeriod, Payment, UsageQuota, UsageRecord (solo lectura), historial de cambios de suscripción (solo lectura), invitación del Dueño inicial, cuentas de staff, concesiones de soporte (solo lectura) y auditoría de plataforma (solo lectura). **No** registra servicios, gastos, archivos, GPS, conductores ni clientes. Muestra contadores agregados (vehículos que ocupan licencia, usuarios activos, última sincronización).
- Seguridad de la consola: MFA TOTP obligatorio (django-otp), sesión corta (30 min inactividad), rate limit de login, lista de IP permitidas opcional por entorno, CSP sin recursos de CDN externos (verificar que Jazzmin sirva sus estáticos localmente), cada inicio, cierre, intento fallido y cambio auditado.
- Personalización Jazzmin: logo y favicon FleetFlow AI, `site_title`/`site_header` "FleetFlow AI · Plataforma", paleta de `04-diseno.md` vía CSS propio, tema claro y oscuro, idioma es-CO, menú ordenado (Inicio comercial, Empresas, Suscripciones y licencias, Planes, precios y módulos, Descuentos y promociones, Cobros y pagos, Cuotas y consumo, Personal NautilusTech, Accesos de soporte, Auditoría), `help_text` en cada campo no obvio y tooltips (ver `04-diseno.md`).

## Estructura propuesta
backend/config; backend/apps/{tenancy,accounts,licensing,platform_admin,panel,fleet,dispatch,expenses,maintenance,tracking,sync,billing,ai,audit,notifications}; mobile/src/{features,db,sync,ui,services}; docs; infra; tests.
- `licensing`: Plan, PlanPrice, Module, PlanModule, Subscription, SubscriptionChange; servicios `entitlements(tenant)`, `assert_module(tenant, code)`, `reserve_vehicle_slot(tenant)` y `consume_quota(tenant, metric, qty, ref)`.
- `platform_admin`: configuración Jazzmin, `ModelAdmin` de plataforma, acciones (activar, suspender, reactivar, invitar Dueño), plantillas y estáticos de marca.
- `panel`: vistas del panel empresarial.
- `billing`: DiscountRule, Promotion, BillingPeriod, Payment, UsageQuota, UsageRecord; cálculo del valor mensual, tarea diaria de estados (vencimientos, gracia) y dashboard comercial. Separado de `licensing` (derechos de uso). Sin pasarela ni facturación electrónica hasta que se autoricen.
API /api/v1; OpenAPI generado y versionado. CI lint, tipos, tests, migraciones, build. Config .env.example sin secretos.

## Aislamiento multiempresa
Esquema compartido con `tenant_id` y tres capas: FK compuestas `(tenant_id, id)`; managers/querysets que exigen empresa y fallan si falta; RLS de PostgreSQL (`SET LOCAL app.tenant_id` por transacción) como defensa adicional. La consola de plataforma usa un rol de BD distinto, limitado a tablas de plataforma. Celery, caché, WebSocket, exportaciones y archivos (`tenants/{tenant_id}/…`) llevan empresa explícita.

## Licenciamiento (validación transaccional)
Registro o reactivación de vehículo, en una transacción:
1. `SELECT … FROM licensing_subscription WHERE tenant_id = :t FOR UPDATE` (serializa operaciones de la misma empresa).
2. Verificar suscripción ACTIVA o PRUEBA y vigente.
3. Contar vehículos que ocupan licencia; si `usados + 1 > max_vehicles` → error `license_limit_reached` (HTTP 409).
4. Insertar/actualizar el vehículo y escribir AuditEvent; commit.

Defensa en BD: trigger `BEFORE INSERT OR UPDATE OF status, deleted_at` en `fleet_vehicle` que repite la verificación con el mismo bloqueo, para que ninguna ruta (consola, shell, script, migración de datos) supere el límite. Reducción del límite: permitida en la consola con confirmación y motivo; no altera vehículos existentes. Pruebas obligatorias: N solicitudes concurrentes con un solo cupo → exactamente una exitosa; reintento idempotente no consume dos cupos.

## Módulos por plan
Catálogo de módulos con código (CORE, INSPECTIONS, DOCUMENTS, MAINTENANCE, REPORTS, SETTLEMENTS, REPORTS_ADVANCED, GPS, GEOFENCES, PASSENGER_LINK, VOICE, OCR, ASSISTANT, ANOMALIES, SMART_REPORTS); reparto por plan según la matriz del documento 06 (ver `sprint-00/01-modelo-datos.md`). `PlanModule` define cuáles incluye cada plan. Verificación en backend en vistas DRF y del panel (permiso `RequiresModule`), sincronización, tareas Celery, WebSocket y exportaciones; error `module_not_in_plan` (HTTP 403). `/me/tenants` y `/sync/bootstrap` entregan los módulos vigentes para que la app oculte lo no contratado. Al bajar de plan, los datos ya registrados se conservan en lectura; los datos capturados offline antes del cambio (`occurred_at` anterior) se aceptan.

## Suspensión
Estado SUSPENDIDA: lectura y exportación según contrato; escrituras de negocio → `subscription_suspended` (HTTP 403 con ayuda). Nunca se borra nada. En `/sync/push`, los eventos de empresa suspendida se guardan íntegros con resultado `held` (persistidos, no aplicados); el dispositivo los marca como recibidos por el servidor sin borrar su copia hasta que se apliquen. Al reactivar, una tarea aplica los eventos `held` en orden con las mismas validaciones; los que fallen pasan a revisión. Login y bootstrap siguen funcionando en modo lectura.

## Sincronización (obligatoria en todos los planes)
Cada escritura local y evento outbox en una sola transacción SQLite. UUID cliente, tenant, actor, device, entity, operation, base_version, occurred_at, payload, schema_version. Estados pending/sending/acked/held/retry/conflict/dead_letter; recuperar sending tras reinicio. Push por lotes (propuesta 100 eventos, GPS separado); respuesta individual ACK/held/retry/conflict/rejected. Servidor transaccional, unique(tenant,event_id), guarda resultado idempotente y hash; mismo ID con payload distinto rechazar. ACK solo tras commit. Las entidades que consumen licencia (vehículos) no son sincronizables desde el dispositivo. Pull incremental cursor opaco por empresa/usuario, tombstones, paginación, cursor actualizado en misma transacción que cambios locales. Bootstrap paginado con snapshot/cursor consistente, incluye plan, módulos y estado de suscripción; resincronización sin borrar outbox. Orden por dependencias (viaje antes de gasto); errores parciales no bloquean otros registros. Backoff exponencial con jitter 2s–5min; disparar al abrir, recuperar red y tareas background permitidas. 401 refrescar token una vez; 403 detener y mostrar ayuda (incluye módulo no contratado y suspensión); 429 respetar Retry-After; 5xx reintentar. Conflicto financiero nunca last-write-wins; revisión humana y versión servidor; asignación servidor autoritativa, cambios locales conservados para revisión. Archivos locales persistentes, checksum SHA256, carga reanudable o reintento, URL firmada, confirmar archivo antes de marcar evidencia sincronizada. No borrar pendientes al logout ni por suspensión; advertir y proteger por identidad; cambio de empresa aísla datos (una base SQLite por usuario y empresa). Cuota local y alerta de espacio. Cifrado SQLite mediante solución validada (SQLCipher si compatible), claves SecureStore; no guardar tokens en SQLite. Offline login solo sesión previamente autenticada y dentro de ventana configurable propuesta 72h; primer login requiere red. Revocación offline no instantánea: riesgo documentado. Indicador permanente: sin conexión N pendientes, sincronizando X/Y, sincronizado hora, error/revisión, retenido por suspensión; progreso basado en ACK, no temporizador. Centro de sincronización manual. Backend no conoce pendientes nuevos de dispositivo desconectado; mostrar último estado reportado.

## Mapas (ADR-018 y ADR-026)
- **Estado actual (Sprint 07)**: MapLibre en el panel detrás de `FleetMap`; sin Google hasta autorizar su facturación y sin mapa en la app. Lo que sigue describe la integración futura con Google.
- Web: Google Maps JavaScript API cargada solo en Mapa, Historial y Geocercas. Las posiciones llegan por WebSocket y se dibujan sobre el mapa ya cargado: **una carga de mapa por visita a la pantalla**, no por actualización.
- Móvil: Google Maps SDK vía `react-native-maps` (`PROVIDER_GOOGLE`) en development build.
- Routes, Places y Geocoding solo por acción explícita del usuario, a través del backend (`RouteProvider`, `Geocoder`), con límites por empresa, registro de consumo por servicio y caché máximo de 30 días.
- Sin conexión no se muestra mapa: lista de paradas y aviso "Mapa no disponible sin conexión"; GPS, gastos y viajes siguen funcionando.
- Claves por ambiente y por plataforma, restringidas; cuotas diarias; alertas de presupuesto; ninguna clave en Git. No se activa facturación sin autorización.

## GPS
Disponible solo si el plan incluye el módulo GPS. Rastreo con infraestructura propia: ninguna posición genera solicitudes a Google. Capturar durante servicio/jornada autorizada, no fuera de ella. Punto UUID, lat/lon, precisión, velocidad, heading, timestamp captura/recepción, device, trip, tenant. Propuesta 30s movimiento, 120s detenido; adaptar batería y precisión; lotes offline. Última ubicación por timestamp de captura, no recepción; descartar coordenadas inválidas, marcar baja precisión. WebSocket autorizado por tenant, snapshot REST al reconectar; fallback polling. Estados reciente <=90s, atrasado <=5min, desconectado >5min (configurables). Geocercas con histéresis y deduplicación. Historial particionado por tiempo, índices espaciales; retención propuesta 90 días GPS detallado, agregados según contrato; validar privacidad y costo. 1000 vehículos x 8h x 30 días x 120 puntos/h = 28,8M puntos/mes. Pruebas reales pantalla apagada, túneles, ahorro batería, cierre forzado; no prometer ejecución garantizada iOS/Android. GPS teléfono no sustituye hardware antirrobo.

## IA
Disponible según módulos VOICE, OCR y ASSISTANT del plan, con cuotas. Adaptadores proveedores STT/OCR/LLM; audio/foto offline en cola, procesamiento online salvo modelo local validado. JSON schema estricto: category, amount, currency, quantity, unit, odometer, date, missing_fields, confidence; validar rangos y confirmar usuario antes de contabilizar. No inventar campos. Asistente admin usa herramientas de consulta predefinidas con tenant y permisos, no SQL libre ni escrituras; mostrar filtros, periodo, fuente y cobertura. Proteger contra prompt injection en facturas; no enviar datos innecesarios; cuotas por plan, timeout, fallback manual, auditoría y costos. No retener audio más de lo necesario (propuesta 7 días tras confirmación).

## Modelo comercial y entitlements (ADR-024)
Fuente obligatoria: `docs/06-modelo-comercial-licenciamiento.md`.
- **Cobro mensual por vehículo contratado** (`max_vehicles`), no por empresa, conductor, uso ni posición GPS. Precio por plan versionado en `PlanPrice`; la suscripción guarda el precio pactado y cada periodo de cobro guarda una copia inmutable de precio, cupo y descuento. Ningún precio, descuento o reparto de módulos es una constante del código: todo se edita en Jazzmin, con motivo y auditoría.
- **Entitlements centralizados**: `licensing.entitlements(tenant)` devuelve plan, módulos, cuotas y estado. Se lee de la base en cada operación (sin caché), para que un cambio aplique de inmediato. Lo consumen el permiso DRF `RequiresModule`, el decorador del panel, el registro de handlers de sync, las tareas Celery, los consumidores WebSocket, las exportaciones y los adaptadores de IA. El cliente nunca es autoridad.
- **Offline**: el móvil guarda los entitlements con `fetched_at` y los usa 72 h para mostrar u ocultar funciones. Si el plan cambió mientras el teléfono estaba sin red, los eventos de un módulo retirado con `occurred_at` posterior al cambio quedan `held` para revisión, nunca se pierden.
- **Estados de suscripción**: una tarea Celery diaria (hora de Colombia) aplica PRUEBA → VENCIDA, ACTIVA → PENDIENTE_PAGO y PENDIENTE_PAGO → VENCIDA, con auditoría. VENCIDA usa el mismo camino que SUSPENDIDA: lectura, exportación y `held`.
- **Cuotas de IA y mapas**: `consume_quota` registra `UsageRecord` en la misma transacción que el resultado y bloquea o avisa según la cuota. La captura manual nunca se bloquea.
- **Dinero**: montos en pesos enteros; porcentajes con `Decimal` y redondeo `ROUND_HALF_UP` al peso, una vez por periodo.
- **Dashboard comercial (Jazzmin)**: empresas activas, en prueba y suspendidas; vehículos contratados, activos y cupos libres; distribución por plan; MRR (suma del valor mensual neto de las suscripciones ACTIVA y PENDIENTE_PAGO, sin pruebas), ARR = MRR × 12; pagos recibidos frente a cobrado; renovaciones, cancelaciones y conversión de pruebas; consumo y costo estimado de IA y mapas. Se calcula con vistas agregadas de plataforma, sin filas operativas de las empresas.
- **Fuera de alcance hasta autorización**: pasarela de pagos colombiana, facturación electrónica DIAN, impuestos y prorrateo.

## Producción del piloto (ADR-029)
Un servidor Linux con Docker Compose (`deploy/compose.prod.yml`). Solo Nginx publica puertos (80 y 443) y termina TLS. Detrás: la aplicación con Daphne (HTTP y WebSocket, 2 procesos por defecto), Celery worker y beat, PostgreSQL + PostGIS, Redis con AOF, SeaweedFS para archivos privados y el contenedor de copias diarias. La configuración de producción no arranca sin secretos fuertes, dominios reales y almacenamiento S3. Registros en JSON con identificador de solicitud; alertas de errores por correo sin datos de la solicitud. Guía de instalación y operación: `docs/sprint-piloto/01-guia-piloto.md`.
