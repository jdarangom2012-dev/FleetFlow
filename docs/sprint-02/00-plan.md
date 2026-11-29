# Sprint 02 — Plan detallado: app móvil offline-first y sincronización

Inicio: 2026-11-29 · Aprobación del arranque: Juan, 2026-11-29.

## Objetivo
Construir el núcleo offline-first obligatorio:
- **App Expo (React Native + TypeScript)** con base SQLite cifrada por usuario y empresa.
- **Outbox transaccional**, con push y pull automáticos e idempotentes.
- **Indicador permanente de sincronización** y centro de sincronización.
- **Backend**: `/sync/push`, `/sync/pull` y `/sync/bootstrap`, con eventos `held` cuando la empresa está suspendida.

## Decisión de alcance (reversible)
Para probar la sincronización de punta a punta hace falta al menos una entidad de negocio que el conductor cree sin conexión. Los servicios llegan en el Sprint 03 y los gastos en el Sprint 04, así que propongo como **entidad piloto la novedad (`Incident`) en su versión mínima**: tipo, gravedad, descripción, fecha original y coordenadas opcionales. Es un requisito existente: módulo CORE, el conductor la reporta (matriz RBAC).

- La gestión web completa de novedades sigue en el Sprint 08.
- El motor queda genérico (registro de manejadores por entidad), de modo que servicios y gastos se conecten después sin reescribirlo.

## Historias y criterios de aceptación
| # | Historia | Criterio |
|---|---|---|
| S2-01 | Dispositivos | Registro de dispositivo por usuario y empresa; último estado reportado (pendientes, última sincronización); revocación |
| S2-02 | Push idempotente | `UNIQUE(tenant, event_id)`. Repetir un evento devuelve el resultado guardado; el mismo ID con otro contenido se rechaza (`payload_mismatch`). El ACK se envía solo después del commit. Resultado individual por evento; un error no bloquea los demás |
| S2-03 | Pull incremental | Cursor opaco y firmado por empresa; incluye tombstones, paginación y filtrado por permisos (el conductor solo ve lo suyo) |
| S2-04 | Bootstrap | Snapshot paginado con cursor consistente; incluye `entitlements` |
| S2-05 | Suspensión | Con la empresa suspendida, el push guarda los eventos como `held` sin aplicarlos. Al reactivar se aplican en orden, sin duplicados |
| S2-06 | Conflictos | La versión base desactualizada devuelve `conflict` con el registro del servidor; la app conserva su copia para revisión |
| S2-07 | Módulos y permisos | Push de un módulo no incluido en el plan → `rejected`; entidad no sincronizable (vehículo) → `not_syncable_offline` |
| S2-08 | App: base local | SQLite cifrada (SQLCipher mediante `expo-sqlite`), una base por (usuario, empresa); la escritura y su evento de outbox van en la misma transacción |
| S2-09 | App: sesión | Tokens en SecureStore, nunca en SQLite. Acceso sin conexión solo con una sesión previa válida y dentro de 72 h. Cerrar sesión no borra pendientes |
| S2-10 | App: motor | Estados pending/sending/acked/held/retry/conflict/dead_letter. `sending` se recupera tras un reinicio. Backoff exponencial con jitter de 2 s a 5 min. Disparo al abrir la app y al recuperar la red. 401 → un refresh; 403 → detener; 429 → `Retry-After` |
| S2-11 | App: interfaz | Barra de sincronización permanente: "Sin conexión · N pendientes", "Sincronizando X/Y" (según ACK), "Sincronizado HH:MM", "Retenidos" y "Revisión". Centro de sincronización. Temas claro, oscuro y automático; ayudas "?" en hoja inferior |
| S2-12 | Pruebas | Backend con pytest. Motor y pantallas con Jest + RNTL, incluidos desconexión, ACK perdido, caída a mitad del envío, 72 h sin conexión, cambio de reloj, conflicto, suspensión y logout con pendientes |

## Fuera de alcance
- GPS y mapas (Sprint 06).
- Servicios y gastos (Sprints 03–04).
- Builds de tienda y EAS: requieren servicios de pago y autorización.
- Pruebas en dispositivos físicos: se documentan como pendientes si no hay un equipo conectado.

## Riesgos
- Verificar SQLCipher con `expo-sqlite` en un development build. Si no hay dispositivo o emulador disponible, se validará la compilación y se registrará como pendiente.
- Las pruebas de Jest usan el SQLite integrado de Node 24 (`node:sqlite`) detrás de la misma interfaz que `expo-sqlite`.
