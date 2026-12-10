# Agenda de servicios, facturado y recordatorios

Fecha: 2026-12-10 · Pedido de Juan en el piloto · Decisión técnica: ADR-031.

## Qué cambia

| Antes | Ahora |
|---|---|
| Dueño, Administrador y Despachador creaban servicios y escribían la tarifa. | **Solo el Administrador y el Dueño agendan** y ven o cambian la **tarifa**. El Despachador ve la agenda, asigna y cancela, sin valores. |
| No existía "facturado". | Campo **Facturado sí/no** con fecha, editable después en el detalle del servicio (tarjeta **Facturación**), con auditoría. |
| La tarifa no se podía corregir después de crear el servicio. | Se corrige en **Facturación** (auditado). |
| La agenda mezclaba todo, empezando por lo más viejo, sin año. | **Próximos / Anteriores**, agrupados por día ("Hoy", "Mañana", "martes 15 de diciembre de 2026"), con filtros de fechas, estado y facturado. |
| La app mostraba una sola lista. | **Hoy**, **Próximos** (con día de la semana), pendientes y terminados. Un servicio de otro día se ve, pero no se inicia antes de su fecha. |
| Sin recordatorios. | **Correo 24 h y 3 h antes** al conductor asignado y a quien agendó (sin la tarifa). Listo para agregar WhatsApp después. |

## Criterios de aceptación (pruebas en `backend/tests/test_agenda_facturacion.py` y `mobile/src/features/services/`)

1. El Administrador agenda un servicio para dentro de 5 días; queda Programado y aparece en Próximos con el año, no en Anteriores.
2. La agenda separa Próximos (del más cercano al más lejano) y Anteriores, y filtra por fechas en el panel y en la API.
3. El Despachador no puede agendar (panel ni API) pero sí ve la agenda y asigna. El Dueño también agenda.
4. Despachador y Auditor no ven tarifa ni facturado (panel ni API). El conductor nunca los recibe en la app.
5. El Administrador marca y desmarca Facturado y corrige la tarifa; queda en auditoría. Ningún otro rol puede, y una empresa no toca servicios de otra.
6. Recordatorios: 24 h y 3 h antes, una sola vez cada uno, al conductor y a quien agendó, sin el valor. Con menos de 3 h solo sale el de 3 h; sin conductor se avisa a quien agendó que falta asignar; cancelados no reciben; conductores sin correo no rompen el envío; la tarea recorre todas las empresas sin mezclarlas.
7. App: secciones Hoy y Próximos en hora de Colombia; el servicio del día 15 se ve el 10 sin botón de iniciar, y el 15 sí pide la inspección.

Resultados: backend **740 pruebas pasan** (13 nuevas; sigue fallando `test_canal_quieto_no_se_desconecta`, que ya fallaba antes de este cambio). App: **111 pruebas pasan** (5 nuevas) y `tsc` sin errores.

## Para que el correo salga de verdad

El piloto tiene `EMAIL_MODE=consola`: el recordatorio se genera pero queda en el registro, no llega a nadie.
Para enviarlo hay que poner `EMAIL_MODE=smtp` y los datos de un buzón (`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`,
`EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`) en `.env.prod`. Requiere decisión de Juan sobre el buzón.

## Despliegue

Incluye la migración `dispatch/0003_facturado_recordatorios` y la tarea `dispatch-reminders` en Celery beat
(reiniciar `worker` y `beat` además de la aplicación).
