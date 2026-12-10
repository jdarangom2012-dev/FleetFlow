# FleetFlow AI --- Modelo comercial y licenciamiento

**Proyecto:** NautilusTech / FleetFlow AI\
**Estado:** requisito de diseño; implementación sujeta a aprobación.\
**Mercado:** Colombia. Moneda COP. Zona horaria America/Bogota.

## 1. Modelo comercial obligatorio

SaaS multiempresa con cobro mensual por vehículo contratado. No cobrar adicionalmente por empresa ni conductor. Panel web y aplicación Android/iOS incluidos.

  Plan               COP por vehículo al mes
  ---------------- -------------------------
  Esencial                            15.000
  Profesional                         30.000
  Inteligente AI                      50.000

## 2. Matriz de funcionalidades

  ------------------------------------------------------------------------------------------------------------------------------------
  Funcionalidad                                                                  Esencial          Profesional       Inteligente AI
  ------------------------------------------------------------------------------ ----------------- ----------------- -----------------
  Vehículos, conductores y viajes                                                Sí                Sí                Sí

  Ingresos, gastos, combustible, peajes y alimentación                           Sí                Sí                Sí

  Rentabilidad por vehículo y viaje                                              Sí                Sí                Sí

  Mantenimiento preventivo y alertas documentales                                Sí                Sí                Sí

  Inspecciones preoperacionales                                                  Sí                Sí                Sí

  App móvil offline y sincronización automática                                  Sí                Sí                Sí

  Dashboard, reportes y Excel                                                    Sí                Sí                Sí

  GPS desde el celular y Google Maps                                             No                Sí                Sí

  Historial de recorridos, geocercas y alertas de velocidad                      No                Sí                Sí

  Control de paradas y seguimiento compartido para pasajeros                     No                Sí                Sí

  Liquidación de anticipos y reportes avanzados                                  No                Sí                Sí

  Registro de gastos por voz                                                     No                No                Sí

  Lectura de facturas por fotografía y OCR                                       No                No                Sí

  Asistente empresarial y consultas en lenguaje natural                          No                No                Sí

  Detección de anomalías, análisis de rentabilidad y recomendaciones de ahorro   No                No                Sí

  Generación inteligente de reportes                                             No                No                Sí
  ------------------------------------------------------------------------------------------------------------------------------------

La IA estará sujeta a cuotas configurables pendientes de dimensionamiento. GPS en vivo requiere conectividad y permisos; offline se conservarán posiciones para sincronización posterior. No prometer mapas Google offline ni rastreo antirrobo. El registro por voz se realizará preferiblemente con el vehículo estacionado.

## 3. Configuración dinámica

Administrar planes, precios, funcionalidades, límites, descuentos y promociones desde Django Admin + django-jazzmin. No codificar tarifas ni reglas comerciales como constantes inmutables. Crear datos iniciales mediante un mecanismo reproducible e idempotente. Versionar precios y conservar las condiciones históricas; desactivar planes sin destruir suscripciones existentes.

## 4. Superadministración exclusiva de NautilusTech

Solo el superadministrador autorizado podrá crear empresas y su administrador inicial, activar o suspender empresas, asignar planes, definir cantidades contratadas, ampliar o reducir licencias, establecer precios especiales, descuentos, promociones y pruebas, administrar renovaciones, registrar pagos, configurar cuotas de IA, consultar consumo externo, ingresos y auditorías. No permitir registro público de empresas. El administrador empresarial utilizará el panel Django/Tailwind/HTMX, no Jazzmin.

## 5. Licenciamiento por vehículo

Cada empresa tendrá una suscripción con un máximo de vehículos autorizados. La mensualidad antes de impuestos será cantidad contratada × precio unitario menos descuentos aplicables. Cobrar por cupos contratados, no por número de conductores ni por posiciones GPS.

Ejemplo: 20 vehículos Profesional × \$30.000 = \$600.000; con descuento autorizado del 5%, \$570.000.

El administrador empresarial podrá registrar vehículos dentro del cupo. Validar límites en backend, API y sincronización offline mediante transacciones y controles de concurrencia. No confiar en el frontend. Definir reglas de activación, desactivación y sustitución; conservar historial y evitar que una reducción de cupos elimine datos. Inicialmente un único plan por empresa; prever planes mixtos futuros sin implementarlos ahora.

## 6. Control de funcionalidades y aislamiento

Implementar entitlements o feature flags centralizados, con validación efectiva en backend, API, panel web, móvil, WebSockets, sincronización, reportes e IA. Ocultar o bloquear acciones no contratadas y explicar mediante ayudas contextuales qué plan las habilita. El cliente móvil no será autoridad sobre licencias. Definir vigencia de permisos offline y reconciliación segura al reconectar.

Aislar datos por empresa en consultas, archivos, caché, canales, exportaciones, IA y sincronización. Auditar cambios comerciales y accesos privilegiados.

## 7. Condiciones comerciales iniciales propuestas

Implementación y capacitación inicial gratuitas; 30 días de prueba configurable sin tarjeta obligatoria; sin cláusula de permanencia; soporte y actualizaciones incluidos. Confirmar estas condiciones con NautilusTech antes de publicación comercial.

## 8. Descuentos por volumen --- pendientes de aprobación

  Vehículos         Descuento propuesto
  ----------- -------------------------
  1--9                               0%
  10--24                             5%
  25--49                            10%
  50--99                            15%
  100 o más     Negociación empresarial

Permitir descuentos personalizados y reglas configurables. No activar descuentos automáticamente hasta su aprobación. Definir precedencia, vigencia, redondeo y no acumulación accidental; preservar condiciones históricas. Evaluar saltos de tarifa entre tramos.

## 9. Ciclo de suscripción

Estados mínimos: en prueba, activa, pendiente de pago, vencida, suspendida y cancelada. Registrar inicio, vencimiento, renovación y periodo de gracia configurable. Definir transiciones autorizadas, acceso por estado, cambios de cupo y precio, y política de prorrateo antes de implementar. Una suspensión no eliminará información ni registros offline pendientes. Definir recuperación segura al reactivar.

## 10. Modelo de datos propuesto

Evaluar Company, Plan, Feature, PlanFeature, PlanPrice, Subscription, VehicleLicense, DiscountRule, Promotion, SubscriptionHistory, BillingPeriod, Payment, UsageQuota, UsageRecord y AuditLog. Validar nombres, relaciones, restricciones, índices y reglas de integridad contra el modelo existente; no duplicar entidades. Usar Decimal y reglas explícitas de redondeo, nunca float para dinero.

## 11. Dashboard comercial en Jazzmin

Mostrar empresas activas, en prueba y suspendidas; vehículos contratados, activos y cupos disponibles; distribución por plan; MRR, ARR, renovaciones, pagos pendientes, cancelaciones, conversión de pruebas, consumo de IA y mapas, y costos operativos estimados. Diferenciar ingresos recurrentes contratados de pagos recibidos; excluir pruebas gratuitas del MRR pagado.

## 12. Facturación y pagos

Inicialmente registro administrativo de pagos y control de suscripciones. Preparar extensión futura para pasarelas colombianas sin contratar servicios externos sin autorización. No confundir control interno de cobros con facturación electrónica DIAN. Impuestos, tratamiento tributario, pasarela, prorrateos y facturación electrónica quedan pendientes de validación.

## 13. Seguridad y pruebas obligatorias

-   Aislamiento multiempresa y permisos exclusivos del superadministrador.
-   Límites de vehículos y operaciones concurrentes, incluyendo API y sincronización offline.
-   Entitlements por plan, cambios de plan y acceso a IA.
-   Cálculos monetarios, descuentos, cambios de precio e historial.
-   Pruebas gratuitas, renovaciones, vencimientos, suspensiones y reactivaciones.
-   Conservación de datos y registros pendientes; idempotencia y auditoría.
-   Validación de cuotas y consumo externo.

## 14. Documentación y flujo de trabajo para Claude

Leer CLAUDE.md y la documentación existente. Incorporar este documento al índice y referenciarlo desde CLAUDE.md. Actualizar arquitectura, modelo entidad-relación, matriz de permisos, contratos API, flujos de contratación y renovación, roadmap, ADR, pantallas Jazzmin y panel empresarial, tooltips y manual ilustrado. Identificar prototipos como tales; sustituirlos por capturas reales cuando exista la aplicación.

Mantener el stack aprobado y el diseño offline-first. No contratar servicios facturables ni cambiar tecnologías sin autorización. Identificar contradicciones con requisitos previos y presentar su resolución propuesta, sin modificar silenciosamente decisiones aprobadas.

Antes de programar, presentar diseño técnico, modelo de datos, riesgos, decisiones pendientes, criterios de aceptación y sprints propuestos. Esperar aprobación expresa. No iniciar implementación, despliegue ni push sin autorización.

## 15. Registro de decisiones

**Definido:** cobro mensual por vehículo, tarifas iniciales de \$15.000/\$30.000/\$50.000 COP, multiempresa y superadministración Jazzmin.

**Propuesto:** condiciones comerciales iniciales, descuentos por volumen y diseño detallado de entidades.

**Pendiente:** impuestos, límites y costos reales de IA/mapas, reglas de prorrateo, política offline de licencias, pasarela y facturación electrónica. Planes mixtos quedan para una etapa futura.
