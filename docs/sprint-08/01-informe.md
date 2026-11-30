# Sprint 08 — Informe de entrega: documentos, mantenimiento e incidentes

Fecha: 2026-11-29 · Estado: **listo para revisión de Juan**. Git local, sin push, sin despliegue y sin servicios de pago. `CLAUDE.md` y el documento 06 no se modificaron.

## Resultado
- **Documentos** de vehículos y conductores, con vencimiento, archivo, renovación y alertas según Ajustes.
- **Mantenimiento**: planes por km o fecha y órdenes que llevan el vehículo al taller y lo devuelven.
- **Incidentes**: gestión con historial, fotos, cierre, reapertura y orden de reparación.
- **App**: documentos sin conexión, novedades con fotos y botón de emergencia.
- Incluido en **todos los planes**.

## Verificado en el emulador
| Prueba | Resultado |
|---|---|
| Actualizar desde el Sprint 07 | Conserva la sesión y descarga los documentos |
| Documentos | Se ven los del conductor y el SOAT del vehículo asignado |
| Novedad con foto en modo avión | Quedaron 2 pendientes; al volver la señal llegaron las dos |

## Errores encontrados y corregidos
1. Las tablas del panel desbordaban la pantalla en celular.
2. Un archivo rechazado por permiso o suspensión (403) quedaba como fallido para siempre en el teléfono; ahora espera y se reintenta.

## Pruebas y evidencias
| Suite | Resultado |
|---|---|
| Backend | **452 en verde**, 71 nuevas |
| App (Jest) | **82 en verde**, 12 nuevas, y 1 omitida |
| Navegador (Playwright) | **43 en verde**, 8 nuevas |
| Capturas reales | 12 en `evidencias/`, en la sección 12 del manual |

## Decisiones que puedes cambiar (ADR-027)
1. **Un documento vencido avisa, pero no bloquea** la asignación ni la salida.
2. **El costo de una orden no entra al margen**, para no contarlo dos veces si la factura ya es un gasto.

## Límites
- No hay notificaciones push ni correo: los avisos se ven al abrir el panel o la app.
- No consulta al RUNT ni certifica vigencia legal.
- Los km dependen del odómetro que registra el conductor.
- El botón de emergencia abre el marcador; no despacha ayuda. La llamada se probó con pruebas automáticas, no con un teléfono real.
- La app no muestra mantenimiento al conductor, según la matriz de permisos.
- Un plan no se edita: se desactiva y se crea otro.
- No está probado en un celular físico.
