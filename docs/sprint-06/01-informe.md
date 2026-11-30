# Sprint 06 — Informe de entrega: dashboard, rentabilidad, reportes y Excel

Fecha: 2026-11-29 · Estado: **listo para revisión de Juan**. Git local, sin push, sin despliegue y sin servicios de pago. `CLAUDE.md` y el documento 06 no se modificaron.

## Resultado
- **Dashboard** operativo (hoy, viajes, km, alertas) y financiero (ingreso, costo, margen, tendencia de seis meses, vehículos y categorías), con periodo a elección.
- **Rentabilidad por vehículo y por viaje.** Los gastos del vehículo sin servicio se reparten por km o por viaje, según Ajustes, y la suma es exacta al peso.
- **Conciliación** entre los dos reportes y **avisos de cobertura**: servicios sin tarifa, viajes sin gastos y gastos por aprobar.
- **Siete reportes** con Excel. Clientes, rutas y comparativo, desde Profesional.
- **API** con las mismas reglas.

## Escenario de costos (`02-escenario-arranque.md`)
Recomiendo usar **$16.344.000 al mes** para un arranque pequeño: fundador, una persona de soporte y gastos básicos. El equilibrio queda en **766 vehículos**, y desde 923 se mantiene al crecer el soporte. Para el piloto, «Solo fundador» ($7.000.000) lo baja a 329. Los salarios salen de avisos publicados; lo demás son supuestos. **Los precios siguen provisionales.**

## Errores encontrados y corregidos
1. **El panel y la app mostraban "No se pudo completar la operación" en lugar del motivo real** (por ejemplo, que falta el comprobante). Existía desde sprints anteriores; tiene prueba.
2. **El encabezado del panel se desbordaba en celular** y el ícono del calendario no se veía en tema oscuro.

## Pruebas y evidencias
| Suite | Resultado |
|---|---|
| Backend | **315 en verde**, 71 nuevas |
| App (Jest) | 55 en verde, sin cambios en la app |
| Navegador (Playwright) | **28 en verde**, 5 nuevas |
| Capturas reales | 9 en `evidencias/`, en la sección 10 del manual |

Los colores del gráfico se validaron para daltonismo y contraste en claro y oscuro.

## Decisiones (ADR-025)
- El reparto se calcula al consultar; no se guarda. `CostAllocation` no es tabla.
- Excel con openpyxl 3.1.5 (código abierto, fijada con hashes). Se genera en el momento, hasta 20.000 filas y un año.
- `POST /exports` como trabajo en segundo plano no hizo falta.

## Límites
- El margen es **estimado**: no incluye mantenimiento programado, depreciación, nómina ni seguros. El combustible es el comprado, no el consumido.
- El ingreso es la tarifa del servicio, no dinero recibido.
- Si cambia el método de reparto o se aprueba un gasto viejo, los reportes pasados cambian: no hay cierre contable de periodos.
- Las rutas se agrupan por el texto de las direcciones tal como se escribió.
- El Dueño del plan Esencial ve los reportes básicos; los avanzados, con candado.
- El esquema OpenAPI generado omite el detalle de varias vistas (comprobantes, auditoría, reportes): falta declararles serializador.
- El rendimiento se verificó por cantidad de consultas (no crece con los datos), no con una prueba de carga.
