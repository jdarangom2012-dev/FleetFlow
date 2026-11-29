# Sprint 05 — Informe de entrega: comercial y licenciamiento v2

Fecha: 2026-11-29 · Estado: **listo para revisión de Juan**. Git local, sin push, sin despliegue y sin servicios de pago. `CLAUDE.md` y el documento 06 no se modificaron.

## Resultado
- **Catálogo del documento 06**: precios 15.000/30.000/50.000 COP como versiones editables, "Inteligente AI", reparto exacto de funciones por plan y sin mínimo por empresa. **Los precios están configurados, pero no cerrados** (ver Economía).
- **Estados**: pago pendiente opera con aviso; vencida deja lectura y retiene lo que envíen los teléfonos. Una tarea diaria aplica los cambios y emite los cobros. Nada se borra.
- **Módulos por plan** en panel, API, sincronización y app. Lo no incluido se explica con el plan que lo habilita. Al bajar de plan, los anticipos y liquidaciones quedan en lectura.
- **Descuentos marginales por tramo** y promociones, inactivos hasta que se aprueben. Con los tramos propuestos, 24 vehículos Profesional pagan $697.500 y 25 pagan $724.500.
- **Cobro interno**: un periodo por mes con copia inmutable, y pagos registrados a mano que no se duplican y se anulan con motivo. No es factura electrónica.
- **Cuotas** de IA y mapas: la base está lista y probada; se usará cuando existan esas funciones.
- **Consola y panel** comerciales. El soporte no ve montos.

## Economía (`02-margen-equilibrio.md`)
| | Análisis anterior | Con el documento 06 |
|---|---:|---:|
| Ingreso por vehículo | $40.200 | $28.500 |
| Margen bruto | 66 % | 60,5 % |
| Punto de equilibrio | 1.700 vehículos | **2.611 vehículos** |

Usa la misma mezcla de planes (30/55/15) y el mismo costo fijo supuesto ($45.000.000). Si los descuentos por volumen se activan, el equilibrio sube a unos 2.697. Son supuestos sin cotizar, y el costo del asistente, las anomalías y los reportes inteligentes no está incluido: el margen real de Inteligente AI será menor que el 54,6 % calculado.

## Pruebas y evidencias
| Suite | Resultado |
|---|---|
| Backend (pytest, PostgreSQL real) | **244 en verde**, 54 nuevas del modelo comercial: dinero y redondeo, descuentos de 1 a 150 vehículos, estados con reloj simulado, concurrencia (cuotas, pagos y periodos), aislamiento entre empresas, permisos por rol, consola y soporte. RLS forzada en 8 tablas más |
| App (Jest) | **55 en verde**, 5 nuevas |
| Navegador (Playwright) | **23 en verde**, 4 nuevas |
| Capturas reales | 10 en `evidencias/`, en la sección 9 del manual |

Cinco pruebas anteriores se actualizaron porque fijaban reglas que este sprint cambia por decisión tuya: reparto de módulos, vencida en lugar de suspendida al terminar la vigencia, y el formulario y la lista de modelos de la consola.

## Decisiones tomadas con la recomendación del informe v0.3
Son configurables o reversibles: gracia de 10 días, 5 días para pagar, prueba de 30 días, precio pactado que no cambia con la lista, un solo beneficio por periodo y soporte sin montos. La primera versión de precio rige desde el 2026-11-29.

## Límites y pendientes
- **El APK no se recompiló**: los cambios de la app (saldo de anticipos según el plan y avisos de estado) están probados con Jest, no en el emulador.
- **La tarea diaria** está programada, pero en desarrollo no corre sola: necesita el planificador de Celery, que llega con el despliegue.
- **Renovación**: el precio pactado se respeta hasta que el superadministrador lo cambie; no hay un proceso de renovación automática.
- **Solicitudes de cambio** de la empresa siguen siendo un mensaje auditado, sin bandeja propia en la consola.
- **Pendiente de decisión**: impuestos, prorrateo, pasarela, factura electrónica, valores de las cuotas y activación de descuentos.
- `CLAUDE.md` todavía dice que los precios son propuestas; es coherente con que aún no están cerrados.
