# Sprint 00 — Registro de decisiones de arquitectura (ADR)

v0.2 (2026-11-28): ADR-002 y ADR-010 ajustados; nuevos ADR-013 a ADR-016 por requisitos obligatorios de CLAUDE.md.

Formato: contexto, decisión, alternativas, consecuencias, estado, responsable. Fecha de todas: 2026-11-28. Responsable de aprobar: Juan (NautilusTech). Estado inicial: **Propuesta**. Aprobaciones de Juan del 2026-11-29 en `07-registro-decisiones.md`; la tabla siguiente resume el estado vigente.

| ADR | Estado |
|---|---|
| 001–007, 010, 012 | Aceptado como baseline (aprobación del arranque de Sprint 01, 2026-11-29) |
| 002 (Django 5.2 LTS), 013, 014, 015, 016 | **Aceptado** 2026-11-29 |
| 008 Mapas | Reemplazado por ADR-018 |
| 009 IA, 011 Privacidad | Pendiente (proveedor / revisión jurídica) |
| 018 Google Maps Platform + abstracción | **Aceptado** 2026-11-29 |
| 017 Stack obligatorio y versiones | **Aceptado** (exigido por CLAUDE.md) |

## ADR-001 Monolito modular Django
- **Contexto**: equipo pequeño, MVP, multiempresa estricta.
- **Decisión**: un proyecto Django con apps `tenancy, accounts, fleet, dispatch, expenses, maintenance, tracking, sync, billing, ai, audit, notifications`; sin microservicios.
- **Alternativas**: microservicios (complejidad operativa), FastAPI (menos baterías incluidas para admin/auth).
- **Consecuencias**: despliegue simple; límites entre apps se cuidan con servicios de dominio y pruebas de importación.

## ADR-002 Versiones y lockfiles
- **Contexto v0.2**: django-jazzmin 3.0.5 (última, 2026-11-28) declara soporte oficial para Django 4.2, 5.0, 5.1, 5.2 y 6.0; **no declara 6.1**. Al ser obligatorio Jazzmin, la versión de Django queda condicionada.
- **Decisión**: Python 3.12 (en contenedor `python:3.12-slim`), **Django 5.2 LTS** (soporte de seguridad hasta abril de 2028; alternativa 6.0.x si se prefiere, con fin de soporte más cercano), DRF 3.18.x, django-jazzmin 3.0.x, django-otp, Celery 5.7.x, Channels 4.3.x, PostgreSQL 16 + PostGIS 3.x, Redis 7.x; Expo SDK 58 / RN 0.88, TypeScript estricto. Lockfiles: `uv.lock` (o `requirements.txt` con hashes vía pip-tools) y `package-lock.json`.
- **Condición**: Sprint 01 empieza con un spike que verifica compatibilidad DRF↔Django 5.2, Jazzmin (incluido tema oscuro y estáticos locales sin CDN), drf-spectacular, GeoDjango y expo-sqlite+SQLCipher; si alguna falla, se baja a la última combinación compatible y se actualiza este ADR.
- **Consecuencias**: el `python` del PATH del equipo (MSYS2 3.14) no se usa.

## ADR-003 Entorno local en Docker Compose
- **Decisión**: `postgis/postgis:16-3.x`, `redis:7`, `web` (Django), `worker` (Celery), `beat`, `channels` en Compose. Puerto de Postgres del contenedor publicado en **5434** (5433 lo usa otro proyecto del equipo) para no chocar con el PostgreSQL 16 nativo.
- **Alternativas**: instalar PostGIS/GDAL nativo en Windows (frágil).
- **Consecuencias**: Docker Desktop debe estar corriendo; consumo de RAM a vigilar con el emulador.

## ADR-004 Aislamiento multiempresa
- **Decisión**: esquema compartido con `tenant_id`; tres capas: (1) FK compuestas `(tenant_id, id)`, (2) managers/querysets que exigen tenant y fallan si falta, (3) **RLS de PostgreSQL** con `SET LOCAL app.tenant_id` por transacción, usuario de BD sin `BYPASSRLS`. Tareas Celery, caché (prefijo por tenant), WebSocket (grupo por tenant), exportaciones y archivos (prefijo `tenants/{id}/`) llevan tenant explícito. La consola Jazzmin usa un rol de BD distinto, limitado a tablas de plataforma y a la vista agregada `platform_tenant_usage`.
- **Alternativas**: esquema por empresa (django-tenants) — migraciones lentas con muchas empresas; base por empresa — costo.
- **Consecuencias**: algo más de complejidad en migraciones; aislamiento verificable con pruebas A↔B.

## ADR-005 Autenticación
- **Decisión**: Web: sesión Django, cookie HttpOnly/Secure/SameSite=Lax, CSRF, MFA TOTP obligatorio para Dueño/Admin/Financiero. Móvil: access token 15 min + refresh rotativo con detección de reuso, en SecureStore (nunca en SQLite). Hash Argon2. Login offline solo con sesión previa y dentro de `offline_login_hours` (72 h propuesto), desbloqueo local con biometría/PIN.
- **Consecuencias**: revocación offline no es instantánea (riesgo aceptado y documentado).

## ADR-006 Sincronización offline-first
- **Decisión**: outbox SQLite transaccional + `/sync/push` idempotente + `/sync/pull` por `ChangeLog` con cursor opaco firmado; una base SQLite por (usuario, empresa). Conflictos: maestros y asignación → servidor gana y la versión local se conserva para revisión; financieros → revisión humana siempre.
- **Alternativas**: PowerSync/WatermelonDB/ElectricSQL (dependencia externa y costo; posible revisión futura).
- **Consecuencias**: mayor código propio, control total sobre reglas financieras y multiempresa.

## ADR-007 GPS: motor propio, sin Traccar inicialmente
- **Decisión**: puntos desde la app (expo-location + task-manager, foreground service en Android) hacia `/tracking/batch`; PostGIS particionado. Traccar solo si se integra hardware GPS dedicado.
- **Consecuencias**: no se duplica motor; la calidad depende del teléfono (documentado como no antirrobo).

## ADR-008 Mapas — **reemplazado por ADR-018** (2026-11-29)
- **Decisión**: MapLibre (web y móvil) con proveedor de tiles comercial a elegir tras cotizar (MapTiler, Stadia, u OpenMapTiles propio). Prohibido usar tiles públicos de OSM en producción.
- **Estado**: **Pendiente de decisión** (costos).

## ADR-009 IA (voz, OCR, extracción)
- **Decisión**: interfaz de adaptadores `SpeechToText`, `ReceiptOCR`, `ExpenseExtractor` con salida JSON schema estricta; proveedor elegido por costo/calidad en es-CO medidos en Sprint 07. Confirmación humana obligatoria; asistente solo con herramientas de consulta predefinidas.
- **Estado**: **Pendiente** de proveedor.

## ADR-010 Panel empresarial con Django templates + HTMX + Tailwind
- **Decisión**: panel empresarial (`/app/`) server-rendered, independiente del Django Admin, (HTMX, Alpine mínimo si hace falta), Tailwind con build local, iconos Lucide, fuentes empaquetadas localmente. Mapa como isla JS con MapLibre.
- **Alternativas**: SPA React (duplicaría lógica de permisos y doble stack de UI).

## ADR-011 Privacidad y retención
- **Decisión**: minimización (pasajeros: solo número y referencia), GPS solo durante servicio/jornada autorizada, retención configurable (GPS 90 d, audio 7 d tras confirmar), logs sin tokens ni audio.
- **Estado**: **Pendiente revisión jurídica** (Ley 1581/2012). No se afirmará cumplimiento certificado.

## ADR-012 Almacenamiento de archivos
- **Decisión**: S3 compatible privado (MinIO en desarrollo), URLs firmadas de corta vida, verificación sha256/MIME/tamaño, escaneo antimalware antes de `VERIFICADO`.

## ADR-013 Superadministración con Django Admin + django-jazzmin (obligatorio)
- **Contexto**: `CLAUDE.md` exige que solo el Superadministrador de NautilusTech gestione empresas, planes, licencias y suscripciones, mediante Django Admin con Jazzmin y marca FleetFlow AI.
- **Decisión**: consola en prefijo configurable (`/nt-admin/` por defecto) solo para `is_staff`; MFA obligatorio (django-otp TOTP), sesión 30 min, rate limit, IP allowlist opcional; registra únicamente modelos de plataforma; acciones con motivo y confirmación; personalización con `JAZZMIN_SETTINGS`/`JAZZMIN_UI_TWEAKS`, CSS de la paleta y plantillas propias para tooltips accesibles; etiqueta de entorno visible. Grupos: "Superadministrador" y "Soporte (solo lectura)".
- **Alternativas**: consola propia en HTMX (más trabajo, sin necesidad), django-unfold (no cumple el requisito).
- **Consecuencias**: Jazzmin condiciona la versión de Django (ADR-002); actualizaciones de Jazzmin se prueban en staging; se agregan pruebas que garantizan que ningún usuario de empresa entra a la consola.

## ADR-014 Licenciamiento por cantidad de vehículos
- **Decisión**: `Subscription.max_vehicles` por empresa; ocupan licencia los vehículos no eliminados en ACTIVO o TALLER. Validación en dos capas: servicio de dominio con `SELECT … FOR UPDATE` sobre la suscripción y trigger PostgreSQL que repite la verificación. Vehículos solo se crean/reactivan en línea; no son sincronizables. Reducir el límite no afecta vehículos existentes. Facturación sobre licencias contratadas.
- **Alternativas**: contador en Redis (no transaccional con la BD), `SERIALIZABLE` global (más reintentos), validar solo en la app (inseguro).
- **Consecuencias**: altas de vehículos de una misma empresa se serializan (volumen bajo, aceptable). **Aceptado 2026-11-29**: INACTIVO libera cupo; reducir el límite solo bloquea nuevas altas.

## ADR-015 Módulos por plan
- **Decisión**: catálogo `Module` + `PlanModule`; verificación en backend (`RequiresModule`) en API, panel, sync, Celery, WebSocket y exportaciones; la app recibe `entitlements` en bootstrap/pull y solo los usa para ocultar opciones. Sin excepciones por empresa en el MVP (posible "complemento" futuro mediante ADR).
- **Consecuencias**: cada módulo nuevo declara su código y pruebas de plan.

## ADR-016 Suspensión sin pérdida de datos
- **Decisión**: suspensión = solo lectura/exportación; nada se borra. Eventos de sync recibidos durante la suspensión se guardan como `held` (payload íntegro) y se aplican al reactivar con las mismas validaciones; los fallidos van a revisión. El dispositivo nunca borra pendientes por suspensión.
- **Alternativas**: rechazar con `retry` y dejar los datos solo en el dispositivo (riesgo de pérdida si el teléfono se daña o se cierra sesión).
- **Estado**: **Aceptado** 2026-11-29.

## ADR-017 Stack obligatorio y restricciones (CLAUDE.md)
- **Contexto**: el 2026-11-29 `CLAUDE.md` fijó el stack tecnológico y las restricciones obligatorias.
- **Decisión**: adoptar íntegramente la tabla de stack de `02-arquitectura.md`, con las versiones verificadas en `08-versiones.md`. Lo siguiente queda prohibido sin autorización: sustituir tecnologías, crear microservicios y contratar servicios de pago. Habrá tres ambientes: desarrollo, pruebas y producción. Las pruebas usan pytest + pytest-django (backend), Jest + RNTL (móvil) y Playwright (E2E web).
- **Consecuencias**: el trabajo con Tailwind en Windows usa el binario standalone mediante django-tailwind-cli, sin Node en producción. Para el CI local se usa el mismo contenedor que en el resto del equipo.
- **Estado**: Aceptado.


## ADR-018 Proveedor cartográfico inicial: Google Maps Platform con capa de abstracción (reemplaza ADR-008)
- **Fecha**: 2026-11-29 · **Decidió**: Juan (NautilusTech) · **Estado**: **Aceptado**.
- **Contexto**: había que elegir proveedor de mapas para el piloto en Colombia (Medellín y Valle de Aburrá). `CLAUDE.md` lista MapLibre en el stack, pero Juan autorizó explícitamente Google Maps como proveedor inicial, con ruta de migración a MapLibre y OpenStreetMap.
- **Decisión**:
  - **Superficies**:
    - Panel web: Google Maps JavaScript API, cargada bajo demanda solo en las pantallas de mapa.
    - Móvil: Google Maps SDK para Android e iOS mediante `react-native-maps` (`PROVIDER_GOOGLE`, config plugin de Expo, development build).
  - **GPS con infraestructura propia**: Expo Location + TaskManager; PostGIS para historial y geocercas; Channels/WebSockets para tiempo real. **Ninguna actualización de posición genera solicitudes a Google.**
  - **APIs bajo demanda**: Routes, Places y Geocoding se usan solo por acción explícita del usuario (botón "Calcular ruta", autocompletado al crear una parada), siempre a través del backend y nunca en procesos automáticos.
  - **Capa de abstracción cartográfica**:
    - Web: interfaz JS `MapProvider` (crear mapa, marcadores, polilíneas, polígonos, ajustar vista, eventos).
    - Móvil: componente `FleetMap`, que aísla `react-native-maps`.
    - Backend: interfaces `Geocoder` y `RouteProvider`, con adaptadores `google` y `null`.
    - Una implementación MapLibre/OSM se puede agregar sin tocar las pantallas.
  - **Offline**: no se asume que Google Maps funcione sin internet. La captura GPS, los gastos y los viajes funcionan sin mapa. Sin conexión se muestran la lista de paradas o puntos y el aviso "Mapa no disponible sin conexión".
  - **Datos de Google en nuestra base**: solo coordenadas y `place_id`, con la limitación de caché de los términos (coordenadas de Geocoding y Routes, máximo 30 días consecutivos). Las coordenadas oficiales de paradas y geocercas las fija el usuario sobre el mapa o vienen del GPS propio. Así, una futura migración a MapLibre no muestra contenido de Google sobre mapas ajenos.
  - **Control de costos**:
    - Un proyecto de Google Cloud por ambiente.
    - Claves restringidas:
      - web: por referrer HTTP y solo Maps JavaScript API;
      - Android: por paquete y SHA-1;
      - iOS: por bundle ID;
      - backend: por IP y solo Geocoding y Routes.
    - Cuotas diarias por API.
    - Alertas de presupuesto al 50, 90 y 100 %.
    - Métrica propia de solicitudes por servicio y por empresa.
    - Claves en variables de entorno, nunca en Git.
  - **Autorización previa**: no se activa la facturación ni se crean claves sin autorización de Juan. Mientras tanto, desarrollo usa el adaptador `null`.
- **Alternativas**: MapLibre + tiles comerciales (ADR-008 original); MapLibre + tiles OSM propios (requiere infraestructura); Mapbox.
- **Consecuencias**:
  - La carga de mapa web tiene costo variable.
  - El SDK móvil nativo no tiene costo según la documentación actual de Google.
  - Hay dependencia del proveedor, mitigada por la capa de abstracción.
  - Antes del piloto hay que revisar los términos para el caso de uso de seguimiento de flota comercial (`09-google-maps-condiciones.md`).
  - `CLAUDE.md` sigue listando "Mapas: MapLibre"; este ADR registra la autorización de Juan.

## ADR-019 Contexto de seguridad por parámetros de sesión de PostgreSQL (Sprint 01)
- **Fecha**: 2026-11-29 · **Estado**: Aceptado (implementado en Sprint 01).
- **Decisión**: el contexto `app.tenant_id`, `app.user_id`, `app.scope` (`tenant`, `platform`, `system`) y `app.invitation_token_hash` se fija con `set_config(..., false)` y se limpia siempre al terminar la solicitud (`DbContextMiddleware`). Las políticas RLS separan la lectura de la escritura: las suscripciones solo se escriben en alcance platform/system, la auditoría solo admite inserción y la consola no ve filas operativas. Las funciones `SECURITY INVOKER` que necesitan cruzar empresas (verificar que el staff no tenga membresías, indicadores de la consola) cambian temporalmente a `system` y restauran el valor.
- **Consecuencias**: con un *pooler* en modo transacción (PgBouncer) habrá que pasar a `SET LOCAL` dentro de transacciones explícitas. Por ahora se usa `CONN_MAX_AGE=0`, una conexión por solicitud.

## ADR-020 Jazzmin 3 (AdminLTE 4) y respuestas de error que no deshacen la auditoría
- **Fecha**: 2026-11-29 · **Estado**: Aceptado.
- **Decisión**:
  - Jazzmin 3 usa AdminLTE 4 y controla el tema con `data-bs-theme`. La hoja `fleetflow-admin.css` replica los tokens oficiales sobre ese atributo y usa `default_theme_mode=auto`.
  - Con `ATOMIC_REQUESTS`, toda excepción manejada por DRF revierte la transacción. Por eso los rechazos que deben quedar registrados devuelven una respuesta RFC 7807 sin lanzar excepción (`problem_response`): intentos fallidos de inicio de sesión y revocación de sesiones por reuso de refresh.
- **Consecuencias**: cada vista nueva que necesite auditar un rechazo debe seguir el mismo patrón, y una prueba debe verificar que el registro persiste.

## ADR-021 Motor de sincronización implementado (Sprint 02)
- **Fecha**: 2026-11-29 · **Estado**: Aceptado.
- **Decisiones**:
  - **Servidor**:
    - Registro de manejadores por entidad (`apps/sync/registry.py`). Cada entidad declara su módulo, permisos, validación, visibilidad y forma.
    - Las entidades que consumen licencia (vehículo) devuelven `not_syncable_offline`.
    - Cada evento se procesa en su propio savepoint y se guarda en `SyncEvent` con su resultado para responder igual a los reintentos.
    - `ChangeLog` es de solo inserción.
    - `POST /sync/results` informa el estado actual de eventos ya enviados, en especial de los retenidos que se aplicaron al reactivar la empresa.
  - **Dispositivo**:
    - Una base SQLCipher por (usuario, empresa), con clave aleatoria de 256 bits en SecureStore (`AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY`).
    - El orden de envío es la secuencia local, no la hora (resiste cambios de reloj).
    - `sending` se recupera como `retry` al iniciar.
    - El backoff es exponencial con jitter completo entre 2 s y 5 min.
    - Hay una sola sincronización en curso a la vez.
    - Las ediciones locales pendientes no se pisan con datos del pull.
  - **Entidad piloto**: novedad (`incidents.Incident`) en versión mínima. Su gestión web llega en el Sprint 08.
  - **Pruebas**: el motor se prueba con SQLite real (`node:sqlite` de Node 24) detrás de la misma interfaz que `expo-sqlite`. Hay además una prueba de integración contra el backend real (`FF_API_URL`).
- **Consecuencias**:
  - Servicios y gastos (Sprints 03–04) se conectan registrando su manejador.
  - Las reglas financieras (nunca last-write-wins) se implementan en esos manejadores.

## ADR-022 Integridad operativa en la base de datos (Sprint 03)
- **Fecha**: 2026-11-29 · **Estado**: Aceptado.
- **Decisiones**:
  - **Licencias**: el trigger `ff_enforce_vehicle_license` bloquea la fila de la suscripción con `FOR UPDATE` y rechaza altas o reactivaciones que superen el máximo. Es una segunda capa, además del servicio `reserve_vehicle_slot`. El bloqueo y el conteo se hacen en alcance `system`, porque la RLS no deja a la empresa bloquear su propia suscripción.
  - **Solapes**: dos `ExclusionConstraint` (btree_gist) sobre el `tstzrange` de las asignaciones VIGENTE: uno por conductor y otro por vehículo. La concurrencia la resuelve PostgreSQL, no la aplicación.
  - **Transiciones**: el servidor es la única autoridad (`dispatch.services.ALLOWED`).
    - El conductor solo avanza servicios propios.
    - Una gestión en su nombre exige motivo.
    - Cancelar exige motivo, y odómetro si el viaje estaba abierto.
    - Para salir se requiere una inspección del mismo vehículo y conductor en las últimas 12 h, sin hallazgo crítico pendiente.
  - **Reasignación con el conductor sin señal**: su avance llega como `conflict` con el registro del servidor. El pull le entrega un borrado (tombstone) y su copia local queda para revisión.
  - **FK compuestas `(tenant_id, …)`** en todas las relaciones de flota, servicios e inspecciones.
- **Consecuencias**: la ventana de 12 h para la inspección queda configurable a futuro mediante `TenantSettings`.

## ADR-023 Comprobantes y almacenamiento de archivos (Sprint 04)
- **Fecha**: 2026-11-29 · **Estado**: Aceptado. Modifica en parte el ADR de archivos (S3 privado).
- **Contexto**: las imágenes de MinIO no se pudieron descargar en este equipo (Docker Hub denegó el acceso y quay.io respondió 401). El teléfono sube comprobantes sin conexión estable, y cada archivo debe verificarse antes de contar como evidencia.
- **Decisiones**:
  - **S3 de desarrollo: SeaweedFS** (`chrislusf/seaweedfs`, código abierto, Apache 2.0) en `127.0.0.1:8333`, con credenciales solo en `.env`. Producción sigue siendo Azure Blob Storage o cualquier S3 compatible, vía `django-storages`. El código no depende del proveedor. `manage.py preparar_almacenamiento` crea el bucket privado en desarrollo.
  - **Carga a través del backend** (`POST /api/v1/attachments`, multipart) en lugar de URLs prefirmadas de subida. El servidor:
    - comprueba la firma real del archivo (JPEG, PNG o PDF), el tamaño (máximo 10 MB) y el SHA-256 declarado;
    - guarda en `tenants/{empresa}/expenses/{gasto}/{uuid}.{ext}`;
    - responde de forma idempotente por id y por hash.
  - Con archivos de 10 MB como máximo, el costo de pasar por el backend es aceptable y evita que llegue al bucket un archivo sin validar.
  - **Descarga** únicamente por el backend, con verificación de permiso y de empresa. Si el gasto es de otra empresa o de otro conductor, la respuesta es 404. Nunca hay URLs públicas.
  - **Teléfono**: la foto se copia al almacenamiento privado de la app (`Paths.document/comprobantes`) y se calcula su SHA-256 sin conexión. Se sube solo cuando el outbox confirmó el gasto. Un error de red se reintenta con backoff; un rechazo 4xx (archivo inválido) queda para revisión.
  - **`fetch` de Expo**: desde el SDK 52, Expo reemplaza el `fetch` global por `expo/fetch`, que no acepta la parte `{uri, name, type}` de React Native en FormData. La foto se adjunta como Blob con el `File` de expo-file-system, inyectado en `HttpClient`. Hallado en el emulador: la petición fallaba antes de salir del teléfono.
- **Pendiente**:
  - Escaneo antimalware (ClamAV) antes de marcar `VERIFICADO`. Requiere un servicio adicional; se propondrá antes de producción.
  - Retención y borrado de archivos según la política legal que se defina.
- **Consecuencias**:
  - Las subidas consumen ancho de banda y workers del backend.
  - Si en el futuro se aceptan archivos grandes (video), se volverá a evaluar el uso de URLs prefirmadas con verificación posterior.

## ADR-024 Modelo comercial y licenciamiento por vehículo (`06-modelo-comercial-licenciamiento.md`)
- **Fecha**: 2026-11-29 · **Estado**: **Aceptado** (Juan, 2026-11-29). Modifica ADR-015 (reparto de módulos) y amplía ADR-013 y ADR-014.
- **Contexto**: Juan incorporó `docs/06-modelo-comercial-licenciamiento.md` como documento obligatorio. El documento define el cobro mensual por vehículo (Esencial 15.000, Profesional 30.000 e Inteligente AI 50.000 COP), una matriz de funcionalidades, la configuración comercial en Jazzmin, estados de suscripción con periodo de gracia, descuentos y promociones, y el registro administrativo de pagos. Lo ya construido (Sprints 01 a 04) usa precios propuestos de 5.000, 10.000 y 15.000 COP, otro reparto de módulos y cuatro estados de suscripción.
- **Decisiones propuestas**:
  - **Sin entidades duplicadas**: los nombres del documento se mapean a los existentes (Company → `Tenant`, Feature → `Module`, PlanFeature → `PlanModule`, SubscriptionHistory → `SubscriptionChange`, AuditLog → `AuditEvent`). Entidades nuevas: `PlanPrice`, `DiscountRule`, `Promotion`, `BillingPeriod`, `Payment`, `UsageQuota` y `UsageRecord`. `VehicleLicense` no se crea como tabla: el cupo sigue siendo `Subscription.max_vehicles` con el conteo transaccional (ADR-014), y el historial de ocupación sale de la auditoría de estados del vehículo.
  - **Catálogo de módulos** alineado con la matriz del documento:
    - Todos los planes: `CORE`, `INSPECTIONS`, `DOCUMENTS`, `MAINTENANCE` (pasa a Esencial) y `REPORTS`.
    - Profesional en adelante: `SETTLEMENTS` (nuevo; anticipos y liquidaciones salen de `CORE`), `REPORTS_ADVANCED` (nuevo), `GPS`, `GEOFENCES` (incluye alertas de velocidad) y `PASSENGER_LINK` (incluye el control de paradas por GPS).
    - Inteligente AI: `VOICE`, `OCR`, `ASSISTANT`, `ANOMALIES` (nuevo) y `SMART_REPORTS` (nuevo).
    - Las paradas básicas de un servicio (recogida y destino) siguen en `CORE`, porque sin ellas no existe el servicio.
  - **Precios versionados**: `PlanPrice` guarda precio por vehículo y vigencia (`valid_from`, `valid_to`). Cambiar un precio crea una versión nueva y nunca edita la anterior. Cada suscripción toma el precio vigente al contratar, o un precio especial autorizado, y cada periodo de cobro guarda una copia de las condiciones aplicadas.
  - **Dinero**: los montos finales siguen en pesos enteros (`BIGINT`). Porcentajes y cálculos intermedios usan `Decimal`, con redondeo explícito `ROUND_HALF_UP` al peso, una sola vez por periodo (no por vehículo). Nunca float.
  - **Estados de suscripción**: PRUEBA, ACTIVA, PENDIENTE_PAGO, VENCIDA, SUSPENDIDA y CANCELADA, con periodo de gracia configurable. VENCIDA se comporta como SUSPENDIDA (lectura, exportación y eventos `held`) y no borra nada.
  - **Entitlements centralizados**: un servicio `entitlements(tenant)` responde módulos, cuotas y estado. Lo usan API, panel, sync, Celery, WebSocket, reportes e IA. El móvil guarda una copia informativa válida 72 h. El servidor siempre decide: un evento offline de un módulo retirado después de su `occurred_at` se guarda `held` para revisión en vez de rechazarse, para no perder datos.
  - **Cobro**: registro administrativo de periodos y pagos en la consola, sin pasarela ni facturación electrónica DIAN. El "estado de cuenta" interno no es una factura.
  - **Descuentos por volumen y promociones**: se modelan con `active = false` por defecto y no se aplican hasta su aprobación.
- **Consecuencias**:
  - Requiere migraciones de datos sobre lo construido: precios, nombre del plan "Inteligente AI", reparto de módulos, nuevos estados y bloqueo por plan de anticipos y liquidaciones.
  - Una empresa Esencial con anticipos o liquidaciones existentes los conserva en lectura.
  - Deja de existir el mínimo mensual por empresa (25.000 COP), porque el documento prohíbe cobrar por empresa.
- **Precisiones al implementar (Sprint 05)**:
  - **Descuento marginal**: cada vehículo recibe el porcentaje de su tramo; agregar uno nunca baja el total. Desde el vehículo 100 no hay descuento automático (se negocia con uno personalizado). Precedencia, sin acumular: promoción, personalizado, volumen. La BD impide tramos solapados.
  - **Periodos** desde el aniversario de inicio de cobro, para no prorratear. Un cambio de cupo o precio aplica al periodo siguiente. Precios, periodos y pagos son inmutables en la BD; se anulan con motivo.
  - **Retiro de módulo** (`ModuleWithdrawal`): decide si un evento offline se aplica, se retiene o se rechaza. La hora del teléfono no es confiable, por eso lo "anterior al retiro" se acepta solo 72 h.
  - **Suspensión** administrativa: un pago nunca la levanta; reactivar vuelve al estado anterior.
  - **Trigger de vehículos**: reconoce PENDIENTE_PAGO y la prueba terminada, con la fecha de Colombia.

## ADR-025 Rentabilidad, reportes y Excel (Sprint 06)
- **Fecha**: 2026-11-29 · **Estado**: Aceptado.
- **Decisiones**:
  - **Ingreso reconocido**: tarifa de un servicio FINALIZADO, una sola vez, en la fecha en que terminó su último viaje, en la zona horaria de la empresa. No es dinero recibido.
  - **Costo**: gastos APROBADOS. El anticipo no es costo. Los pendientes se informan aparte.
  - **Dos vistas que concilian**: por vehículo (gastos con fecha en el periodo) y por viaje (todos sus gastos más su parte de los gastos del vehículo sin servicio). Un puente explica la diferencia y siempre cierra en cero.
  - **Reparto** por km o por cantidad de viajes (`TenantSettings.cost_allocation_method`), con mayor residuo para que sume exacto. Se calcula al consultar. `CostAllocation` deja de ser tabla hasta que exista un cierre contable.
  - **Una sola definición por reporte** (`apps/reports/catalog.py`) para panel, API y Excel.
  - **Excel**: openpyxl. El texto de las personas se guarda como texto literal, nunca como fórmula. Cada exportación queda en la auditoría.
  - **Lectura siempre disponible**: dashboard y reportes funcionan con la cuenta vencida o suspendida.
  - **Sin librería de gráficos**: SVG generado en el servidor, con tabla alterna y ayuda por teclado.
- **Consecuencias**: los reportes pasados cambian si se aprueba un gasto viejo o se cambia el reparto. Un cierre de periodos requeriría guardar resultados.

## ADR-026 Rastreo GPS, mapa y tiempo real (Sprint 07)
- **Fecha**: 2026-11-29 · **Estado**: Aceptado. Concreta ADR-007 y ADR-018. Juan aprobó empezar con MapLibre (gratis) y conectar Google Maps cuando autorice su facturación.
- **Decisiones**:
  - **Privacidad por viaje**: el teléfono captura solo con un servicio en curso, plan con GPS y consentimiento. El servidor vuelve a comprobarlo: el punto debe ser de un viaje del propio conductor y caer dentro de él.
  - **Permiso «mientras se usa la app»** con servicio en primer plano y notificación visible en Android. No se pide ubicación permanente. Consecuencia: se inicia con la app abierta.
  - **Cola aparte del outbox**, en la base cifrada, hasta 20.000 posiciones (varios días). Un fallo del GPS no frena gastos ni cierres. El servidor responde por punto: aceptado, duplicado, rechazado o reintentar (la salida aún no llegó).
  - **PostGIS sin GDAL**: columnas generadas, triggers y SQL parametrizado; evita instalar GDAL en Windows.
  - **Tabla particionada por mes** con RLS forzado en cada partición. Tarea diaria crea particiones y aplica la retención de la empresa.
  - **Orden por hora de captura**: un punto atrasado entra al historial y no mueve la última posición ni dispara alertas.
  - **Geocercas con histéresis** (dos puntos seguidos) y **velocidad sostenida**. Son avisos, nunca sanciones.
  - **WebSocket con ticket** de un solo uso y 60 s, ligado a usuario y empresa; se revalida cada minuto y se renueva a los 15. Si cae, sondeo cada 20 s.
  - **Límite de lectura de Redis en 30 s**: con redis-py 8 el valor por defecto (5 s) cortaba los canales sin movimiento.
  - **`FleetMap`** aísla el proveedor; cambiar a Google es otro adaptador. Las teselas públicas de OpenStreetMap son **solo para desarrollo**: su política no permite uso comercial intensivo. Producción configura `MAP_TILES_URL`.
- **Consecuencias**: antes del piloto hay que elegir teselas propias o un proveedor. La calidad depende del teléfono, su señal y su ahorro de batería; no sustituye un rastreador antirrobo.

## ADR-027 Documentos, mantenimiento e incidentes (Sprint 08)
- **Fecha**: 2026-11-29 · **Estado**: Aceptado; las dos primeras decisiones quedan abiertas a cambio por Juan.
- **Decisiones**:
  - **Un documento vencido avisa y no bloquea.** El sistema solo conoce la fecha que escribe la empresa; no consulta al RUNT ni certifica vigencia legal.
  - **El costo de una orden no entra al margen.** La fuente del costo son los gastos aprobados; sumar ambos contaría dos veces la misma factura.
  - **El estado se calcula al consultar**, con la fecha de la empresa (America/Bogota). No hay tabla de alertas ni tarea nocturna.
  - **Un solo documento actual por tipo y dueño**, garantizado en la base. Renovar reemplaza y conserva; anular restaura el anterior.
  - **Mantenimiento por km o fecha, lo que ocurra primero**, con el odómetro que registra el conductor. A lo sumo una orden abierta por plan.
  - **Taller**: la orden recuerda si fue ella quien puso el vehículo en taller y solo entonces lo devuelve. Nunca activa uno que el Dueño dejó allí. Orden de bloqueo fija: vehículo y luego orden.
  - **Incidente = novedad**: se amplía la entidad del Sprint 02; no se crea otra. La novedad con un servicio ajeno se guarda sin vínculo, para no perderla.
  - **Fotos**: cola aparte en el teléfono, se suben cuando la novedad ya llegó. Máximo cinco, solo imagen, idempotentes por SHA-256. Misma verificación que los comprobantes (`apps/core/files.py`).
  - **Documentos en el teléfono**: los del conductor como entidad propia; los del vehículo dentro del servicio asignado. Al actualizar la app se descarga todo de nuevo, sin tocar pendientes.
- **Consecuencias**: no hay aviso si nadie abre el panel o la app; push y correo quedan para después.

## ADR-028 Voz y lectura de facturas con motores propios (Sprint 09)
- **Fecha**: 2026-11-30 · **Estado**: Aceptado. Concreta ADR-009. Juan autorizó las descargas; no se contrató ningún servicio.
- **Decisiones**:
  - **Motores propios y gratuitos**: faster-whisper `small` (MIT) y RapidOCR con PP-OCRv5 latino (Apache 2.0), en CPU. La voz y las facturas no salen del servidor. Los de pago caben detrás del mismo adaptador, sin activar.
  - **Extracción por reglas es-CO, sin modelo de lenguaje**: explicable, sin costo y sin riesgo de que una factura dé instrucciones.
  - **Lo dudoso queda vacío**: varios valores, cifras incompletas o voz con ruido se ofrecen como opciones y la persona elige.
  - **Nada se contabiliza sin confirmar**: el trabajo produce una propuesta. El gasto nace al confirmar, PENDIENTE, con su origen. Si el trabajo ya no existe, el gasto entra como manual: no se pierde.
  - **Cuota sobre lo medido por el servidor**, solo con resultado útil. Agotarla pausa la IA y no el registro manual. Suspendida, espera.
  - **Privacidad**: consentimiento previo, acceso solo del autor, sin texto en auditoría ni registros. Audio, foto y texto se borran a los `audio_retention_days` (7) de confirmar o descartar, y a los 30 días sin confirmar.
  - **Modelos fijados por revisión y SHA-256**, fuera de Git; nunca se descargan al procesar. Dependencias aparte, con hashes, en `requirements/ai.txt` (`av` menor que 17 por compatibilidad).
- **Consecuencias**: el costo es CPU (más de un segundo por segundo de audio en el equipo de prueba). Las cuotas se dimensionan con mediciones del servidor real.

## ADR-029 Producción del piloto en un solo servidor con Docker Compose (Sprint piloto)
- **Fecha**: 2026-12-01 · **Estado**: Aceptado para el piloto. Concreta ADR-023 en lo que toca a infraestructura. No se contrató nada.
- **Decisiones**:
  - **Un servidor Linux** con Docker Compose (`deploy/compose.prod.yml`): Nginx (único puerto publicado, 80 y 443), aplicación con Daphne (HTTP y WebSocket), Celery worker y beat, PostgreSQL + PostGIS, Redis con AOF, SeaweedFS para archivos privados y un contenedor de copias. Misma imagen para aplicación y tareas, usuario sin privilegios, sistema de archivos de solo lectura.
  - **Daphne** como servidor de aplicación: ya es dependencia; no se agregan paquetes. Nginx entrega los estáticos.
  - **La configuración de producción se niega a arrancar** sin clave secreta fuerte, sin dominios reales, con `ADMIN_URL` por defecto o sin almacenamiento S3. `DEBUG`, la contraseña de demostración y la ejecución inmediata de tareas quedan apagadas aunque el entorno diga otra cosa. Cookies `__Host-`, HSTS de un año sin precarga (`security.W021` silenciado a propósito; la precarga se decide después del piloto).
  - **IP real del cliente**: Nginx reemplaza `X-Forwarded-For` (no lo agrega) y Daphne lo usa, para que los límites de intentos no se puedan burlar.
  - **Registros JSON con identificador de solicitud** y **alertas por correo propias**: sin encabezados, cookies, parámetros ni cuerpo; el mismo error avisa una vez cada 10 minutos. Sin servicios de pago.
  - **Copias diarias** con `pg_dump` y conteos de filas tomados en la misma instantánea, archivos privados, huellas SHA-256 y retención de 14 días. `restore.sh verificar` restaura en una base temporal y compara. Una tarea diaria avisa si la última copia tiene más de 26 horas. La copia fuera del servidor queda en la cotización.
  - **App Android**: `FF_PRODUCCION=1` exige HTTPS público, prohíbe tráfico sin cifrar y exige la llave propia por variables de entorno. La llave vive fuera del repositorio.
  - **Motores de IA fuera de la imagen del piloto** (`WITH_AI=1` los incluye).
- **Consecuencias**: un solo servidor es un punto único de falla, aceptable para un piloto sin cobro con copias diarias. Antes de clientes pagos: copia fuera del servidor, servidor de teselas y revisar el tamaño de la máquina con la prueba de carga.

## ADR-030 La empresa crea personas sin correo (piloto)
- **Fecha**: 2026-12-04 · **Estado**: Aceptado. Pedido por Juan: los conductores muchas veces no tienen correo y en el piloto el correo no sale (modo consola).
- **Decisiones**:
  - **El correo de la cuenta pasa a ser opcional** (`accounts.User.email` admite nulo, sigue siendo único). La base exige usuario o correo (`accounts_user_email_or_username`) y prohíbe el correo vacío.
  - **"Crear persona" es la vía principal** en Usuarios del panel; la invitación por correo queda como opción secundaria. La empresa solo crea Despachador, Financiero, Conductor y Auditor: Dueños y Administradores siguen siendo exclusivos de NautilusTech. Usuario y correo son únicos en toda la plataforma. Si es conductor, se crea (o se vincula) su ficha de Conductores.
  - **Contraseña temporal generada por el sistema, corta y distinta para cada persona** (palabra + 4 números, por ejemplo `Ruta4827`; Juan pidió que fuera fácil de escribir en el celular y descartamos una fija igual para todos). No pasa por las reglas de contraseñas propias; su riesgo (~16 bits) lo acotan el cambio obligatorio al primer ingreso y el bloqueo tras 5 intentos fallidos. Se muestra una sola vez con `Cache-Control: no-store`, con mensaje listo para WhatsApp (`wa.me`, sin API ni costo) y botón de copiar. Obliga a cambiarla al entrar.
  - **Cambio de la temporal dentro de la app**: el inicio de sesión responde `password_change_required` con un permiso firmado de 15 minutos ligado a la contraseña vigente; `POST /api/v1/auth/password/temporary` guarda la nueva y entrega la sesión (o pide MFA). Ya no hay que pasar por el panel web.
  - **Nueva contraseña temporal desde el panel**, sin correo, solo para personas que pertenecen únicamente a esa empresa y no son Dueño ni Administrador (así ninguna empresa afecta el acceso a otra). Cierra las sesiones del panel y del celular. Todo queda en la auditoría de la empresa.
  - `FF_APP_DOWNLOAD_URL`: enlace privado de descarga de la app que se incluye en el mensaje.
- **Consecuencias**: quien no tiene correo no puede recuperar la contraseña por su cuenta; se la restablece el administrador. Se guarda solo lo mínimo del conductor (últimos 4 dígitos del documento), por eso la unicidad es por usuario, no por documento.

## ADR-031 Agenda de servicios, facturado y recordatorios por correo (piloto)
- **Fecha**: 2026-12-10 · **Estado**: Aceptado. Pedido por Juan.
- **Decisiones**:
  - **Permisos nuevos**: `services.schedule` (crear/agendar) y `services.billing` (tarifa y facturado), ambos solo Dueño y Administrador. `services.manage` queda para asignar, reasignar y cancelar (Dueño, Administrador, Despachador). La API quita `fare_cop` e `invoiced` de la respuesta a los demás roles; el teléfono nunca los recibe.
  - **Facturado sí/no** en `dispatch.Service` (`invoiced`, `invoiced_at`). Es un registro administrativo, no factura electrónica DIAN. Se cambia con `dispatch.services.set_billing`, que audita tarifa y facturado (antes y después). Un servicio cancelado no se marca como facturado.
  - **Agenda**: Próximos (desde hoy, ascendente) y Anteriores (antes de hoy, descendente), agrupada por día en hora de Colombia, con filtro de fechas, estado y facturado. En la app: Hoy, Próximos, pendientes de días anteriores y terminados; un servicio de otro día se ve pero no se inicia antes de su fecha.
  - **Recordatorios 24 h y 3 h** antes del inicio con una tarea de Celery beat cada 5 minutos (`dispatch.send_reminders`). Destinatarios: conductor asignado y quien agendó, si tienen correo y siguen activos. Se marcan al enviarse (`reminder_24h_sent_at`, `reminder_3h_sent_at`) sin tocar `version` para no disparar sincronización. Si se agenda con menos de 3 h, solo sale el de 3 h. El mensaje no incluye la tarifa.
  - **Canales**: por ahora solo correo (Juan). El envío está detrás de `reminders.CHANNELS` para agregar WhatsApp después; ningún canal de pago se activa sin autorización.
- **Consecuencias**: el correo solo sale si el servidor tiene `EMAIL_MODE=smtp` con un proveedor configurado; en modo consola el recordatorio queda en el registro. Quien no tiene correo no recibe recordatorio hasta que exista otro canal.
