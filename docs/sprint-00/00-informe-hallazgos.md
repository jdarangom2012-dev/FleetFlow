# Sprint 00 — Informe de hallazgos

Fecha: 2026-11-28 · Autor: Claude (Sprint 00, solo análisis) · Estado: **borrador para aprobación de Juan**

Fuentes leídas completas: `CLAUDE.md`, `README.md`, `docs/01-producto.md`, `docs/02-arquitectura.md`, `docs/03-datos-api.md`, `docs/04-diseno.md`, `docs/05-seguridad-qa-roadmap.md`, `docs/manual.html`.
No se modificó ningún archivo existente. Todo lo producido está en `docs/sprint-00/`.

## 1. Estado del repositorio

- `D:\Obras\FleetFlow` **no es un repositorio Git**. Solo hay 8 archivos de documentación; no hay código, lockfiles, `.env`, `.gitignore` ni CI.
- El README indica "No hay código productivo en este paquete"; coincide con lo encontrado.
- Propuesta (requiere aprobación): `git init` local, rama `main`, `.gitignore` y `.gitattributes` (EOL LF) al iniciar Sprint 01. Sin remoto ni push.

## 2. Inventario del equipo (Windows)

| Herramienta | Encontrado | Evaluación |
|---|---|---|
| SO / HW | Windows 11 Pro 10.0.26300, i5-1135G7, 19,7 GB RAM; C: 86 GB libres, D: 239 GB libres | Suficiente para backend en Docker; emulador Android + Docker simultáneos quedan justos de RAM |
| Git | 2.55.0 | OK. `user.name` global configurado; `core.autocrlf` sin definir → fijar por `.gitattributes` |
| Python | `py -3.12` → 3.12.10 (python.org). **`python` en PATH resuelve a MSYS2 3.14.7** | **Riesgo**: ejecutar `python`/`pip` usa intérpretes distintos. Usar siempre `py -3.12 -m venv` o contenedor |
| uv / poetry | No instalados | Proponer `uv` o pip-tools para lockfile (ADR-002) |
| Node / npm | Node 24.19.0, npm 11.17.0 | OK para Expo; validar compatibilidad con SDK elegido |
| pnpm / yarn | No | No necesarios |
| Expo CLI / EAS CLI | No globales | Normal (se usa `npx expo`); EAS CLI requerido para builds iOS |
| Docker Desktop | 29.7.2, Compose v5.4.0, **daemon detenido** | Debe iniciarse; distro `docker-desktop` en WSL2 parada |
| WSL2 | 2.7.11; distros `docker-desktop` (Stopped), `OpenClawGateway` (Running) | La segunda distro es ajena al proyecto; vigilar conflictos de puertos (5432, 6379, 8000) |
| PostgreSQL | 16.15 nativo como servicio Windows (en ejecución). **PostGIS no instalado** | Recomendado: usar imagen `postgis/postgis` en Docker y **no** el servicio nativo, o cambiar el puerto, para evitar choque en 5432 |
| Redis | No instalado | Usar contenedor |
| GDAL/GEOS/PROJ | No instalados | GeoDjango en Windows nativo es frágil → backend en contenedor Linux |
| SQLite CLI | 3.53.4 (MSYS2) | Útil para inspeccionar bases móviles |
| Java | OpenJDK 17.0.20 (`JAVA_HOME=D:\Android\jdk-17`) | OK para Gradle |
| Android SDK | `D:\Android\Sdk`: platforms 34/36/37, build-tools 34–36, NDK, CMake, emulador, system images | OK. **`adb` no está en PATH** (existe en `platform-tools`) |
| macOS / Xcode | **No disponible** | iOS solo vía EAS Build en la nube + iPhone físico; requiere cuenta Apple Developer (costo) |
| gh CLI, VS Code, winget | Instalados | gh sin uso hasta que se autorice remoto |
| make, watchman | No | No imprescindibles en Windows |

Versiones estables publicadas hoy (índice de paquetes, sin instalar): Django 6.1.3 (pero ver django-jazzmin 3.0.5, que solo declara hasta Django 6.0 → se propone Django 5.2 LTS, ADR-002), DRF 3.18.3, Celery 5.7.0, Channels 4.3.2, Expo SDK 58.1.0, React Native 0.88.1, expo-sqlite 58.0.18. **Compatibilidad cruzada pendiente de verificar** (DRF ↔ Django, drf-spectacular, GeoDjango ↔ PostGIS, SQLCipher en expo-sqlite) antes de fijar lockfiles en Sprint 01.

## 3. Inconsistencias y vacíos en la documentación

Se listan por severidad. "Propuesta" indica la resolución que recomiendo; las marcadas **[D]** requieren decisión de Juan.

### Altas (afectan aislamiento, dinero o sincronización)

1. **Asignación offline vs. servidor autoritativo.** El conductor ve "únicamente vehículos/servicios asignados" y puede iniciar servicios offline, pero "asignación servidor autoritativa". Si el despachador reasigna mientras el conductor está offline y este inicia el servicio, hay dos verdades. Propuesta: el dispositivo registra la transición como evento; el servidor la acepta solo si la asignación vigente en `occurred_at` coincide; si no, queda `conflict` para revisión, sin perder datos locales.
2. **Gastos offline y estados.** No se define si `BORRADOR` existe en servidor ni si el conductor puede pasar a `PENDIENTE` offline. Propuesta: `BORRADOR` solo local; enviar = `PENDIENTE`; aprobación solo en línea por Financiero.
3. **Liquidación, anticipo y viaje sin máquina de estados.** `Advance`, `Settlement` y `Trip` tienen `status` sin valores ni transiciones. Propuesta en `01-modelo-datos.md`.
4. **Estados de servicio incompletos.** Con paradas múltiples, `RECOGIDO` es ambiguo y no hay estado para "inspección hecha / listo". Propuesta: mantener los 7 estados del PRD a nivel servicio y registrar recogidas por parada (`Stop.status`). **[D]** si se acepta.
5. **Rol único por membresía.** `Membership.role` es singular, pero en flotas pequeñas el Dueño suele ser también Financiero. Propuesta: `Membership` con varios roles (`MembershipRole`). **[D]**
6. **Conflictos de ID cruzado entre empresas.** El modelo exige FK coherentes con tenant pero no define cómo. Propuesta: PK UUID global + `UNIQUE(tenant_id, id)` y FK compuestas `(tenant_id, x_id)` en tablas empresariales; RLS como segunda defensa (ADR-004).
7. **Web: sesión vs. JWT.** La API lista `/auth/login` y `/refresh` (tokens), y seguridad pide cookies HttpOnly/CSRF para web. Propuesta: web Django sesión + CSRF; móvil tokens de acceso cortos + refresh rotativo en SecureStore (ADR-005).
8. **Contexto de empresa en la API.** No se define cómo viaja el tenant. Propuesta: encabezado `X-Tenant-ID` validado contra membresía en cada request; nunca deducido del recurso.

### Medias

9. **Entidades faltantes** respecto al PRD: `User`, `Role/Permission`, `Tariff` (tarifas), `ExpenseCategory` (configurable), `Vendor`, `ExpensePolicy` (comprobante obligatorio "según política"), `InspectionTemplate`, `MaintenancePlan`, `TenantSettings` (alertas 30/15/7, GPS 30/120 s, ventana offline 72 h), `SupportAccessGrant` (soporte temporal auditado), `Plan`, `Invoice`, `IdempotencyKey`. Incluidas en la propuesta.
10. **Endpoints faltantes**: `/users`, `/memberships`, `/cost-centers`, `/categories`, `/tariffs`, `/geofences`, `/devices`, `/trips`, transiciones de `/advances`, `/support-access`. Incluidos en `03-contratos-api.md`.
11. **Dinero "Decimal o entero COP".** Hay que elegir uno. Propuesta: `BIGINT` en pesos para importes; `NUMERIC(12,3)` para cantidades (galones/litros) y precio unitario derivado, nunca persistido como verdad.
12. **Planes vs. funciones obligatorias.** Sincronización es obligatoria en todos los planes, pero GPS es de Profesional. El enlace al pasajero (Sprint 09) depende de GPS → en Esencial no puede ofrecerse. **[D]** confirmar.
13. **Soft delete y tombstones.** `deleted_at` "cuando proceda" sin regla. Propuesta: soft delete en todo lo sincronizable (genera tombstone en `ChangeLog`); borrado físico solo por retención.
14. **Manual ilustrado.** En `manual.html` cada "?" repite el texto general de la pantalla, no ayuda por campo como exige `04-diseno.md`. Es un prototipo, pero el catálogo de ayudas debe nacer por campo desde Sprint 01.
15. **Retención.** Audio 7 días y GPS 90 días son propuestas sin base jurídica validada (Ley 1581/2012). **[D]** revisión legal antes del piloto.

### Bajas

16. Fuentes Inter y Poppins son OFL (uso comercial permitido); pendiente confirmar y empaquetarlas localmente (sin CDN).
17. Diseño pide MFA para administradores pero no define método. Propuesta: TOTP en Sprint 01; WebAuthn después.
18. El objetivo general menciona "Seguimiento de servicios para pasajeros"; el PRD exige datos mínimos del pasajero. Se prioriza el PRD (minimización).
19. Hay otro hilo diseñando un modelo de datos multiempresa a partir del objetivo general. **Prevalece esta documentación**; conviene reconciliar ese trabajo contra `01-modelo-datos.md`.

## 4. Riesgos principales

| # | Riesgo | Prob. | Impacto | Mitigación |
|---|---|---|---|---|
| R1 | GPS en segundo plano interrumpido por Android/iOS (ahorro de batería, cierre forzado) | Alta | Alto | Pruebas en físicos desde Sprint 06, foreground service Android, no prometer continuidad |
| R2 | Sin Mac: iOS solo vía EAS en la nube | Alta | Medio | Cuenta Apple Developer, iPhone de prueba, presupuesto EAS |
| R3 | Duplicados o pérdida en sincronización | Media | Crítico | Outbox transaccional, idempotencia `unique(tenant,event_id)`, pruebas de ACK perdido desde Sprint 02 |
| R4 | Fuga entre empresas | Media | Crítico | FK compuestas, managers con tenant obligatorio, RLS, suite de pruebas A↔B por ID/listado/export/WS/archivo |
| R5 | Revocación offline no instantánea (72 h) | Cierta | Medio | Ventana configurable, revocación aplicada al reconectar, documentado al cliente |
| R6 | Costos de IA, mapas y almacenamiento superan precio por vehículo (5.000 COP ≈ 1,2 USD) | Media | Alto | Medir costo/vehículo antes de fijar precios; cuotas por plan |
| R7 | Cifrado SQLite (SQLCipher) incompatible o lento con Expo | Media | Alto | Spike técnico en Sprint 02 antes de fijar |
| R8 | Choque de entorno local (Python 3.14 en PATH, Postgres nativo en 5432, distro WSL ajena) | Alta | Bajo | Backend en Docker, puertos explícitos, venv con `py -3.12` |
| R9 | Volumen GPS (28,8 M puntos/mes a 1000 vehículos) | Media | Medio | Particionado por mes, retención, agregados |
| R10 | Requisitos legales (Ley 1581, facturación electrónica DIAN para el cobro de suscripciones) | Media | Alto | Revisión jurídica y contable antes del piloto pago |

## 5. Decisiones pendientes que bloquean sprints

| Decisión | Bloquea | Recomendación |
|---|---|---|
| Inicializar Git local | Sprint 01 | Sí, sin remoto |
| Roles múltiples por membresía | Sprint 01 | Sí |
| Web con sesión Django + móvil con tokens | Sprint 01 | Sí |
| Estados de Stop/Trip/Advance/Settlement | Sprints 03–04 | Aprobar propuesta |
| Proveedor de mapas/tiles | Sprint 06 | Evaluar MapTiler vs. Stadia vs. propio (costo) |
| Proveedor IA STT/OCR/LLM | Sprint 07 | Adaptador; decidir con costos medidos |
| Push (Expo Push / FCM / APNs) | Sprint 08 | Expo Push en piloto |
| Pagos y facturación electrónica | Sprint 10 | Wompi / Mercado Pago + proveedor DIAN |
| Infraestructura y presupuesto | Sprint 10 | Un VPS Linux para staging en piloto |
| Traccar | Sprint 06 | No usar inicialmente (ADR-007) |
