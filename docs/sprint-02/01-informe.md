# Sprint 02 — Informe de entrega: app móvil offline-first

Fecha: 2026-11-29 · Estado: **listo para revisión de Juan**. Todo está en Git local; no se hizo push, despliegue ni compra de servicios.

## Resultado
- **App Expo SDK 58 (React Native 0.88, TypeScript)**:
  - Base SQLite cifrada con SQLCipher, una por usuario y empresa, con la clave en SecureStore.
  - Outbox en la misma transacción que la escritura.
  - Motor de sincronización automático.
  - Barra de estado permanente y centro de sincronización.
  - Temas claro, oscuro y automático; ayudas "?" en hoja inferior.
- **Backend**:
  - Dispositivos.
  - Push idempotente con resultado por evento.
  - Eventos retenidos (`held`) durante la suspensión y aplicados al reactivar.
  - Pull incremental con cursor firmado y bootstrap paginado.
  - RLS forzada en las nuevas tablas.
  - Página "Dispositivos" en el panel.
- **Entidad piloto**: novedad (decisión reversible del plan). El conductor la reporta sin señal y se envía al volver la red.
- **APK de Android compilado** con SQLCipher y probado en un emulador contra el servidor real: novedad sin red → pendiente → "Sincronizar ahora" → confirmada.

## Pruebas y evidencias
| Suite | Resultado |
|---|---|
| Backend (pytest, PostgreSQL real) | **122 en verde**, 22 de ellas de sincronización |
| App (Jest + React Native Testing Library) | **37 en verde**: 16 del motor sobre SQLite real, 8 de sesión y HTTP, 13 de interfaz |
| Integración app ↔ backend real | **1 en verde**: offline, ACK perdido sin duplicados y segundo dispositivo por bootstrap/pull |
| E2E web (Playwright) | La nueva prueba de "Dispositivos" está en verde |
| Compilación Android | `assembleRelease` exitoso; `libexpo-sqlite.so` incluye SQLCipher (`expo.sqlite.useSQLCipher=true`) |
| Capturas reales | 10 en `evidencias/` (9 de la app en el emulador y 1 del panel), también en la sección 6 del manual |

Pruebas obligatorias de desconexión (docs/05) cubiertas:

| Caso | Dónde |
|---|---|
| Reintento tras ACK perdido sin duplicar | `engine.test.ts`, `integration.test.ts`, `test_ack_perdido_reintento_no_duplica` |
| Caída a mitad del envío y reinicio | `engine.test.ts` (estado `sending` recuperado) |
| 72 h sin conexión | `engine.test.ts`; acceso sin red solo dentro de 72 h en `session.test.ts` |
| Cambio de reloj | Orden por secuencia local; fecha a más de 24 h en el futuro → rechazo con mensaje |
| Cursor paginado | `test_pull_paginado`, `test_bootstrap_paginado_con_cursor_consistente` |
| Conflicto de edición | Servidor (`conflict` con el registro del servidor) y app (copia local conservada para revisión) |
| Token expirado | 401 → un solo refresh y luego se detiene; el reuso de refresh revoca sesiones (Sprint 01) |
| Cambio de empresa | Base distinta por empresa; cursores de otra empresa rechazados |
| Logout con pendientes | Se conservan la base y el outbox |
| Permisos negados | Auditor no reporta; dispositivo revocado → 403; conductor solo ve lo suyo |
| Suspensión | `held` → reactivación → aplicado sin duplicar (servidor y app) |

## Criterios de aceptación
S2-01 a S2-12: ✅, con estas excepciones:
- **SQLCipher en el dispositivo**: la librería quedó compilada con cifrado, pero falta comprobar en tiempo de ejecución que el archivo está cifrado. El APK de prueba es de tipo release y no permite extraer la base; se verificará con un build de desarrollo o un teléfono físico.
- **Pruebas en teléfonos físicos** (pantalla apagada, ahorro de batería): pendientes. Se harán con el GPS en el Sprint 06, como exige docs/05.
- **iOS**: el código es multiplataforma, pero compilar requiere Mac o EAS Build, un servicio de pago que necesita tu autorización.

## Decisiones (ADR-021)
- Motor genérico con registro de entidades: servicios y gastos se conectarán en los Sprints 03 y 04.
- `POST /sync/results` para consultar eventos retenidos.
- Las pruebas usan `node:sqlite` de Node 24 con la misma interfaz que `expo-sqlite`.
- Configuración por ambiente (`app.config.ts`): el HTTP sin cifrar solo se habilita en builds de desarrollo.

## Pendientes y riesgos
- Las decisiones abiertas del Sprint 01 siguen igual: facturación sobre licencias, y estados de paradas, viajes, anticipos y liquidaciones.
- Se creó el emulador `FleetFlow_Test` en tu equipo; los AVD de otros proyectos no se tocaron.
