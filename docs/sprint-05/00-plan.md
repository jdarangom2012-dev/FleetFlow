# Sprint 05 — Plan: comercial y licenciamiento v2

Inicio: 2026-11-29 · Aprobación: Juan, 2026-11-29 ("aprobado"), sobre estas cuatro decisiones: aplicar el documento 06 a lo construido, quitar el mínimo por empresa, descuento marginal por tramo y sprint comercial antes del dashboard. Ajuste aprobado: **recalcular margen y punto de equilibrio con los precios nuevos antes de darlos por cerrados**. Los demás puntos del informe v0.3 se implementan según la recomendación y quedan configurables.

| # | Historia | Criterio de aceptación |
|---|---|---|
| S5-01 | Catálogo oficial | Precios 15.000/30.000/50.000 en `PlanPrice` versionado (sin solapes, nunca se edita una versión), "Inteligente AI", módulos nuevos, mantenimiento en Esencial, anticipos y liquidaciones desde Profesional, sin mínimo por empresa |
| S5-02 | Estados | PENDIENTE_PAGO opera con aviso; VENCIDA deja lectura y sync `held`; tarea diaria con gracia configurable (10 días); nada se borra |
| S5-03 | Módulos por plan | Verificación en panel, API, sync y app. Lo no incluido se explica con el plan que lo habilita. Al bajar de plan, lo registrado queda en lectura; los eventos offline posteriores quedan retenidos |
| S5-04 | Descuentos y promociones | Marginal por tramo (agregar un vehículo nunca baja el total), un beneficio por periodo, inactivos hasta aprobarse |
| S5-05 | Cobro interno | Periodo mensual con copia inmutable, sin doble cobro; pagos idempotentes, anulables con motivo; no es factura DIAN |
| S5-06 | Cuotas | Consumo idempotente y límite por mes, base para IA y mapas |
| S5-07 | Consola y panel | Jazzmin comercial (precios, descuentos, cobros, cuotas, MRR/ARR); soporte sin montos; panel con valor mensual y estado de cuenta |
| S5-08 | Economía | Margen por plan y punto de equilibrio recalculados y reproducibles |
| S5-09 | Pruebas | Documento 06 §13 |

Fuera de alcance: pasarela, factura electrónica, impuestos, prorrateo (los cambios de cupo aplican al periodo siguiente), planes mixtos. Sin push, despliegues ni servicios facturables.
