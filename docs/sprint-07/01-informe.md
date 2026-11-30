# Sprint 07 — Informe de entrega: GPS, mapa, historial, geocercas y alertas

Fecha: 2026-11-29 · Estado: **listo para revisión; falta la prueba en el celular físico de Juan** (`02-guia-celular.md`). Git local, sin push, sin despliegue y sin servicios de pago. `CLAUDE.md` y el documento 06 no se modificaron.

## Resultado
- **App**: captura la ubicación solo durante un servicio en curso, con consentimiento, plan con GPS y notificación visible. Funciona con la pantalla apagada y guarda hasta 20.000 posiciones sin señal.
- **Servidor**: recepción idempotente por lotes, solo de viajes propios, particionada por mes y con retención.
- **Panel**: mapa en vivo con MapLibre, historial por día, geocercas y alertas de velocidad. Desde Profesional.
- **Tiempo real** por WebSocket autorizado, con respaldo por sondeo cada 20 s.

## Medido en el emulador
| Prueba | Resultado |
|---|---|
| Pantalla apagada, en movimiento | Una posición cada 30 s; envío cada minuto |
| Detenido | Una posición cada 120 s |
| Modo avión 3 minutos, pantalla apagada | 7 posiciones guardadas; todas llegaron al volver, con su hora original y sin vacíos |
| Permiso negado | El servicio sigue; la app explica y ofrece dar el permiso |
| Finalizar el servicio | Se apaga el servicio de ubicación de Android |
| El APK de la guía por `adb reverse` | Sincroniza con el servidor local |

## Errores encontrados y corregidos
1. **El tiempo real se caía a los 5 s sin movimiento** por un límite de lectura de Redis. Tiene prueba de regresión.
2. **El odómetro que el conductor escribía se borraba al sincronizar** (desde el Sprint 03).
3. **Cancelar un servicio dejaba ocupados al conductor y al vehículo** en ese horario (desde el Sprint 03).
4. La lista de servicios mostraba primero los más viejos.
5. La notificación no se veía en Android 13 o superior: faltaba pedir su permiso.
6. El historial daba un error de página antes de elegir vehículo, la atribución del mapa no se leía en tema oscuro y las pestañas de la app se partían en dos líneas.

## Pruebas y evidencias
| Suite | Resultado |
|---|---|
| Backend | **381 en verde**, 66 nuevas |
| App (Jest) | **70 en verde**, 15 nuevas, y 1 omitida |
| Navegador (Playwright) | **35 en verde**, 7 nuevas |
| Capturas reales | 15 en `evidencias/`; las principales, en la sección 11 del manual |

En una corrida con el computador compilando Android a la vez, la prueba de tiempo real superó su espera de 40 s. Repetida sin esa carga pasó 4 de 4.

## Decisiones
ADR-026. Comandos de desarrollo con datos ficticios, prohibidos en producción: `simular_gps` y `preparar_prueba_gps`.

## Límites
- **No probado en un celular real**: batería, túneles, ahorro de energía y cierre forzado dependen de la marca. Es lo que mide la guía.
- El emulador no entrega velocidad; las alertas se probaron en el servidor y con datos simulados.
- Las teselas públicas de OpenStreetMap son solo para desarrollo. **Antes del piloto hay que elegir teselas propias o un proveedor.**
- La app no muestra mapa y el conductor no ve el de la empresa. iOS se compila después en la Mac.
- El seguimiento se inicia con la app abierta. Si el celular se reinicia, continúa cuando el conductor vuelve a abrirla.
- Dibujar polígonos no está en el panel; solo círculos (el servidor sí los admite).
- Al terminar antes de tiempo, el horario reservado sigue ocupado hasta la hora planeada.
- El teclado puede tapar el botón «Finalizar servicio»; se cierra con Atrás.
- No hubo prueba de carga de 1.000 vehículos (Sprint 11).
- El APK permite HTTP solo para la prueba local; no es para distribuir.
