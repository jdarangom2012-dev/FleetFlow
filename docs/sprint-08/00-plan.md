# Sprint 08 — Plan: documentos, mantenimiento preventivo e incidentes

Inicio: 2026-11-29 (hora de Colombia) · Aprobación: Juan ("apruebo el Sprint 08"). Se guarda por partes, en este orden.

| # | Historia | Criterio de aceptación |
|---|---|---|
| S8-01 | Documentos | SOAT, técnico-mecánica, licencia, póliza y otros, de un vehículo o de un conductor, con vencimiento y archivo opcional. Renovar conserva el anterior |
| S8-02 | Alertas | Vencido, vence hoy y por vencer según los días de Ajustes (30/15/7), con la fecha de Colombia. Aviso al asignar un servicio, sin bloquear y sin afirmar validez legal |
| S8-03 | Plan de mantenimiento | Por km, por días o ambos (lo que ocurra primero). Próximo, por vencer y vencido, calculados con el odómetro |
| S8-04 | Órdenes | Programada, en curso, cerrada o cancelada. Puede dejar el vehículo en taller y devolverlo al cerrar. Cerrar reinicia el plan |
| S8-05 | Incidentes | Vehículo, servicio, fotos, gestión y cierre con motivo, historial. Contacto de emergencia: la app ofrece la llamada, no garantiza despacho |
| S8-06 | App | Mis documentos y los del vehículo asignado; incidente con fotos sin conexión; botón de emergencia |
| S8-07 | Permisos y planes | Matriz RBAC; todos los planes; lectura si la cuenta está vencida o suspendida |
| S8-08 | Pruebas | Aislamiento, roles, fechas, odómetro, concurrencia, archivos, sincronización y navegador |

Decisiones tomadas para no frenar (reversibles):
- **Un documento vencido avisa, no bloquea** la asignación ni la salida.
- **El costo de una orden no entra al margen**: si la factura se registró como gasto, se contaría dos veces. Se muestra aparte.

Fuera de alcance: notificaciones push y correo automático, integración con MotorManager, inspecciones configurables y lectura automática de documentos (Sprint 09).
