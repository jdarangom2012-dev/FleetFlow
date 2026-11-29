# Sprint 03 — Plan: vehículos, servicios, asignación e inspección

Inicio: 2026-11-29 · Aprobación del arranque: Juan, 2026-11-29.

| # | Historia | Criterio de aceptación |
|---|---|---|
| S3-01 | Vehículos con licencia | El alta y la reactivación validan el cupo en una transacción (`reserve_vehicle_slot` con bloqueo de la fila de suscripción) y además con un trigger en PostgreSQL. N altas concurrentes con un cupo → exactamente una. Placa única por empresa. Inactivar libera el cupo sin borrar el historial. No se sincroniza desde el teléfono |
| S3-02 | Conductores, clientes y centros de costo | CRUD por empresa con RLS. El conductor puede vincularse a un usuario con rol Conductor. Datos mínimos (sin documento completo) |
| S3-03 | Servicios y paradas | Estados BORRADOR→PROGRAMADO→ASIGNADO→EN_CAMINO→RECOGIDO→FINALIZADO y CANCELADO (con motivo). Las transiciones se validan en el servidor. Paradas con secuencia y estado (PENDIENTE/LLEGADO/COMPLETADO/OMITIDO) |
| S3-04 | Asignación sin solapes | Una restricción de exclusión (`btree_gist`, `tstzrange`) impide asignar el mismo conductor o vehículo a dos servicios con horarios cruzados, también con solicitudes concurrentes. Solo vehículos activos y conductores activos |
| S3-05 | Viajes y odómetro | La salida exige odómetro inicial y el cierre el final (final ≥ inicial). Las correcciones de odómetro se auditan. No se cierra el servicio sin odómetro final |
| S3-06 | Inspección | Plantilla configurable (llantas, luces, frenos, fluidos, cinturones). Un hallazgo crítico sin resolver impide salir (EN_CAMINO). Solo Dueño o Administrador resuelven, con motivo |
| S3-07 | Sincronización | El conductor recibe por pull solo sus servicios asignados (con paradas y vehículo). Registra inspección y transiciones sin conexión. El servidor acepta la transición solo si la asignación vigente coincide; si no, queda en conflicto para revisión (hallazgo 1 del Sprint 00) |
| S3-08 | Panel | Vehículos con contador de licencias y aviso al 80 %; conductores; clientes; servicios con creación, paradas, asignación y cancelación; inspecciones críticas por resolver. Todo con ayudas "?" |
| S3-09 | App | Pestaña Servicios: línea de tiempo con solo el siguiente paso válido, inspección antes de salir y odómetro. Todo funciona sin conexión |
| S3-10 | Pruebas y evidencias | pytest (licencias, solapes concurrentes, transiciones, aislamiento A↔B, permisos), Jest/RNTL, E2E y capturas en el emulador |

Fuera de alcance: tarifas, gastos y anticipos (Sprint 04); GPS y mapa (Sprint 06); enlace para pasajeros (Sprint 09).
