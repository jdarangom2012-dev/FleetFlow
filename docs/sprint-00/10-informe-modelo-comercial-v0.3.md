# Informe de integración del modelo comercial · documentación v0.3

Fecha: 2026-11-29 · Fuente: `docs/06-modelo-comercial-licenciamiento.md` y `CLAUDE.md` (releídos completos) · Estado: **para aprobación de Juan**. Solo se cambió documentación: **no se tocó código**. `CLAUDE.md` y el documento 06 no se modificaron, y nada está en un commit todavía.

## 1. Resumen
El documento 06 se integró en toda la documentación como fuente obligatoria del modelo comercial:
- Cobro mensual por vehículo contratado: Esencial 15.000, Profesional 30.000 e Inteligente AI 50.000 COP.
- Matriz de funcionalidades por plan.
- Precios versionados y editables en Jazzmin.
- Seis estados de suscripción con periodo de gracia.
- Descuentos y promociones inactivos hasta su aprobación.
- Registro administrativo de periodos y pagos.
- Cuotas de IA y mapas.
- Dashboard comercial.

La propuesta técnica está en **ADR-024 (propuesto)**. Hay **11 puntos** que chocan con lo ya aprobado o construido, o que el documento deja abiertos. Necesitan tu decisión (sección 3).

## 2. Archivos actualizados
| Archivo | Cambio |
|---|---|
| `01-producto.md` | Sección Comercial reescrita con la tabla oficial de precios y funcionalidades, la fórmula de la mensualidad, las condiciones iniciales y los descuentos propuestos. Seis estados de suscripción. Funciones ampliadas del Superadministrador |
| `02-arquitectura.md` | Catálogo de módulos ampliado. Nueva sección "Modelo comercial y entitlements": cobro por vehículo, entitlements centralizados y su vigencia offline, tarea diaria de estados, cuotas, reglas de dinero, dashboard comercial con fórmulas de MRR y ARR, y lo que queda fuera de alcance. Apps `licensing` y `billing` y menú de Jazzmin actualizados |
| `03-datos-api.md` | Entidades comerciales nuevas, estados, categoría de auditoría BILLING, endpoints de solo lectura y errores nuevos |
| `sprint-00/01-modelo-datos.md` | Mapeo de nombres del documento 06 a las entidades existentes. Entidades nuevas: `PlanPrice`, `DiscountRule`, `Promotion`, `BillingPeriod`, `Payment`, `UsageQuota` y `UsageRecord`. Cálculo de la mensualidad. Tabla de transiciones de estado. Entitlements en el móvil |
| `sprint-00/02-matriz-rbac.md` | Acciones comerciales en la consola (precios, descuentos, pagos, cuotas; el soporte sin montos). Anticipos y liquidaciones pasan a `SETTLEMENTS`. Filas nuevas para reportes avanzados, alertas de velocidad, control de paradas, anomalías y reportes inteligentes. Estados PENDIENTE_PAGO y VENCIDA. Sección 4 con los cambios |
| `sprint-00/03-contratos-api.md` | §8 nueva: forma de `entitlements`, `GET /tenant/subscription`, `GET /tenant/billing-periods`, `POST /tenant/subscription/change-requests`, errores `subscription_expired` y `quota_exceeded`, `module_not_in_plan` que dice qué plan habilita el módulo, eventos offline de un módulo retirado como `held` |
| `04-diseno.md` | Pantallas comerciales de Jazzmin (inicio comercial, precios, ficha de suscripción, descuentos, cobros, cuotas). Panel de suscripción con valor mensual y estado de cuenta. Candado con "Disponible en Profesional". Banners de pago pendiente y vencida. Catálogo de ayudas comerciales |
| `05-seguridad-qa-roadmap.md` | Pruebas del documento 06 §13 detalladas. **Roadmap v0.3 propuesto** (sección 5). Decisiones pendientes actualizadas |
| `sprint-00/04-adr.md` | **ADR-024** Modelo comercial y licenciamiento por vehículo (propuesto) |
| `sprint-00/07-registro-decisiones.md` | Sprint 04 y documento 06 registrados. Tabla de pendientes comerciales |
| `manual.html` (+ generador) | **Sección 9** con 6 prototipos de Jazzmin y 2 del panel, 35 ayudas nuevas (145 en total), marcados "prototipo, pendiente de aprobación" |
| `README.md` | Índice de la documentación con el documento 06 (el documento pide incorporarlo al índice) |

## 3. Contradicciones y decisiones que necesito
### 3.1 Con lo ya construido (Sprints 01 a 04)
| # | Hoy | Documento 06 | Propuesta |
|---|---|---|---|
| 1 | Precios sembrados 5.000 / 10.000 / 15.000 COP | 15.000 / 30.000 / 50.000 COP ("Definido") | Migración de datos con `PlanPrice` versionado. ¿Desde qué fecha rige? |
| 2 | Plan "Inteligente" | "Inteligente AI" | Renombrar (el código interno `INTELIGENTE` no cambia) |
| 3 | Anticipos y liquidaciones en `CORE`, es decir, en todos los planes (ADR-015, aprobado por ti) | Liquidación de anticipos solo desde Profesional | Módulo nuevo `SETTLEMENTS`. Los gastos siguen en todos los planes. En Esencial, lo ya registrado queda en lectura |
| 4 | Mantenimiento preventivo solo desde Profesional (ADR-015) | Incluido en Esencial | Mover `MAINTENANCE` a Esencial |
| 5 | Estados PRUEBA, ACTIVA, SUSPENDIDA, CANCELADA | Agrega pendiente de pago y vencida, con gracia | PENDIENTE_PAGO (opera normal con aviso) y VENCIDA (como suspendida: lectura y `held`). Gracia de 10 días (propuesta) |

### 3.2 Con documentos o instrucciones anteriores
| # | Choque | Propuesta |
|---|---|---|
| 6 | `CLAUDE.md` dice "Los precios … son propuestas pendientes de validación"; el documento 06 los marca como "Definido" | Que prevalezca el documento 06 para los precios. Si quieres, ajusta esa frase de `CLAUDE.md` (es tu archivo; no lo toqué) |
| 7 | `01-producto` v0.2 y el modelo `Plan` tienen un **mínimo de 25.000 COP por empresa**; el documento 06 dice "No cobrar adicionalmente por empresa" | Eliminar el mínimo |
| 8 | El panel y la RBAC hablaban de "facturas de NautilusTech"; el documento 06 pide no confundir el control de cobros con la facturación electrónica DIAN | Llamarlo "estado de cuenta". La factura electrónica queda pendiente |
| 9 | La app hoy rechaza (`rejected`) un evento de un módulo que no está en el plan; el documento 06 §6 pide una "reconciliación segura al reconectar" y no perder registros | Si el plan cambió mientras el teléfono estaba offline, el evento queda `held` para revisión |

### 3.3 Vacíos del documento 06
| # | Tema | Propuesta |
|---|---|---|
| 10 | **Saltos de tarifa en los descuentos por tramo** (el documento pide evaluarlos). Con Profesional, 24 vehículos pagan 684.000 y 25 pagan 675.000; 49 pagan 1.323.000 y 50 pagan 1.275.000. Agregar un vehículo saldría más barato | Opción A: descuento marginal por tramo (cada vehículo recibe el porcentaje de su tramo). Opción B: nunca cobrar menos que el máximo del tramo anterior. Recomiendo A, por ser simple de explicar. Los descuentos siguen inactivos hasta tu aprobación |
| 11 | Precio de las suscripciones existentes cuando cambia la lista | Respetar el precio pactado hasta la renovación, con aviso |

Otras propuestas menores, ya documentadas y fáciles de cambiar:
- El Soporte ve si una empresa está al día, pero no ve montos.
- Se aplica a lo sumo un descuento por periodo.
- `VehicleLicense` no es tabla (ver ADR-024).
- Las paradas básicas del servicio siguen en todos los planes; el control de paradas por GPS es de Profesional.
- En el panel, las funciones de un plan superior se ven con candado y explicación; en la app no aparecen.

## 4. Qué cambia en el código cuando lo apruebes (no hecho)
- **Migraciones de datos** sobre lo ya construido:
  - Precios con `PlanPrice`.
  - Nombre del plan.
  - Módulos nuevos y nuevo reparto.
  - Estados nuevos de suscripción.
  - Eliminación del mínimo mensual.
- **Anticipos y liquidaciones** (Sprint 04): pasar de `CORE` a `SETTLEMENTS` en el panel, la sync y la app; la app oculta la tarjeta de saldo en Esencial.
- **Servicio único `entitlements(tenant)`** para todas las verificaciones. Hoy existe `assert_module`, que se reutiliza.
- **Entidades nuevas** de cobro, descuentos, promociones y cuotas, con su consola Jazzmin y el dashboard comercial.
- **Tarea diaria de estados** y banners en el panel y la app.

## 5. Roadmap propuesto
Sprints 00 a 04 entregados. Recomiendo que el **Sprint 05 sea "Comercial y licenciamiento v2"**, porque el reparto de módulos y los estados que define cambian lo que verifica cada sprint posterior:

| Sprint | Contenido |
|---|---|
| 05 | Comercial y licenciamiento v2 (sección 4), con las pruebas del documento 06 §13 y el manual |
| 06 | Dashboard, rentabilidad por vehículo y viaje, reportes y Excel (+ reportes avanzados en Profesional) |
| 07 | GPS, mapa, historial, geocercas y alertas de velocidad |
| 08 | Documentos, mantenimiento preventivo (Esencial) e incidentes |
| 09 | Voz y OCR con confirmación y cuotas |
| 10 | Enlace a pasajero y control de paradas; asistente, anomalías y reportes inteligentes |
| 11 | Observabilidad y piloto; pasarela y facturación electrónica solo si se autorizan |

Si prefieres mantener el dashboard como Sprint 05, el modelo comercial pasaría al 06, sin otros cambios.

## 6. Qué no se hizo
- No se programó nada.
- No se modificaron `CLAUDE.md` ni el documento 06.
- No se hizo commit, para que revises el diff (`git diff`).
- No se contrató ni se activó ningún servicio.
- Impuestos, prorrateo, pasarela, facturación electrónica y cuotas de IA siguen pendientes, como dice el documento 06 §15.
