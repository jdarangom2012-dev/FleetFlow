# Sprint 03 — Informe de entrega: vehículos, servicios, asignación e inspección

Fecha: 2026-11-29 · Estado: **listo para revisión de Juan**. Git local, sin push ni despliegue ni servicios de pago.

## Resultado
- **Vehículos con licencia en la base de datos.** El límite contratado se valida en dos capas: el servicio, que bloquea la suscripción, y un trigger de PostgreSQL. Ni altas simultáneas ni scripts pueden superarlo. Inactivar libera el cupo; "en taller" lo sigue ocupando.
- **Conductores, clientes y centros de costo.** Cada conductor se vincula a la cuenta con la que usa la app.
- **Servicios.** Tienen paradas (recogida y destino), estados validados en el servidor e historial con origen: panel, app o API.
- **Asignación sin cruces de horario.** Restricciones de exclusión en PostgreSQL impiden que el mismo conductor o el mismo vehículo tengan dos servicios a la vez, también con solicitudes simultáneas. Además se verifican capacidad, vehículo activo y conductor activo.
- **Viajes y odómetro.**
  - La salida exige el odómetro inicial y que no sea menor que la última lectura. El cierre exige el final, mayor o igual al inicial.
  - Las correcciones de odómetro quedan auditadas.
- **Inspección preoperacional.** Un hallazgo crítico en llantas, frenos o cinturones impide salir hasta que el Dueño o el Administrador lo resuelvan, con motivo.
- **App.**
  - Pestaña "Servicios" con los servicios asignados y su línea de tiempo.
  - Solo se muestra el siguiente paso válido.
  - Inspección, salida, recogida y cierre funcionan **sin señal**.
- **Reasignación con el conductor sin señal.** Si el despachador reasigna mientras el conductor está desconectado, lo que el conductor registró queda en "Revisión" sin perderse, y el servicio sale de su lista.
- **Panel.** Nuevas páginas: Vehículos (contador de licencias, aviso al 80 %, límite alcanzado), Conductores, Clientes, Servicios (agenda, creación, asignación, cancelación con motivo, historial) e Inspecciones (hallazgos por resolver). Todas con ayudas "?".

## Pruebas y evidencias
| Suite | Resultado |
|---|---|
| Backend (pytest, PostgreSQL real) | **157 en verde**: 19 de flota y servicios, 4 del panel y RLS forzada verificada en las 12 tablas nuevas |
| Concurrencia | 6 altas de vehículo por API con 1 cupo → exactamente 1 creada. 4 asignaciones simultáneas del mismo conductor y vehículo → exactamente 1 |
| App (Jest) | **41 en verde**: 4 nuevas de servicios (inspección obligatoria, hallazgo crítico, odómetro, flujo completo sin red, pull que no pisa el avance local, reasignación en conflicto) |
| E2E web (Playwright) | 3 nuevas en verde, con capturas |
| Emulador Android (APK actualizado) | Recorrido real sin señal: inspección → salida (45.240 km) → recogida → cierre (45.288 km). Al volver la red, el servidor confirmó FINALIZADO. El panel muestra el historial marcado "App" y el odómetro |
| Capturas reales | 12 en `evidencias/`, incluidas en la sección 7 del manual |

## Decisiones (ADR-022)
- Integridad en la base de datos: trigger de licencias, exclusión GiST para solapes y FK compuestas por empresa.
- Para salir se exige una inspección del mismo vehículo y conductor en las últimas 12 h. La ventana podrá configurarse más adelante.
- Estados de paradas y viajes según tu aprobación (PENDIENTE/LLEGADO/COMPLETADO/OMITIDO; ABIERTO/CERRADO/CORREGIDO).

## Pendientes y riesgos
- **Tarifas por cliente**: se registra la tarifa de cada servicio; las tarifas reutilizables quedan para el Sprint 04 o el 05.
- **Gastos, anticipos y liquidaciones (Sprint 04)**: siguen pendientes de tu decisión los estados de anticipos y liquidaciones.
- **Prueba en teléfono físico**: sigue pendiente para el Sprint 06, junto con el GPS.
