# Sprint 00 — Matriz de permisos (RBAC) propuesta

Estado: **propuesta** · v0.3 (2026-11-29): agrega las acciones comerciales de `06-modelo-comercial-licenciamiento.md` (ADR-024) · v0.2 (2026-11-28): agrega superadministración, licencias y módulos por plan. Validar con clientes piloto. Principio: **denegar por defecto**.

Orden de evaluación de cada operación de empresa: (1) autenticación, (2) membresía activa en la empresa de `X-Tenant-ID`, (3) estado de suscripción (suspendida → solo lectura/exportación), (4) módulo incluido en el plan, (5) rol, (6) alcance del objeto (p. ej., asignado al conductor), (7) licencia cuando la operación consume cupo.

## 1. Nivel plataforma (consola Django Admin + Jazzmin)

Roles: **SA** Superadministrador NautilusTech · **SP** Soporte plataforma. Ningún rol de empresa tiene acceso a la consola.

| Acción en la consola | SA | SP | Cualquier usuario de empresa |
|---|---|---|---|
| Iniciar sesión en `/nt-admin/` (con MFA) | ✅ | ✅ | ❌ |
| Ver empresas, planes, suscripciones e indicadores de uso | ✅ | ✅ | ❌ |
| Crear empresa | ✅ | ❌ | ❌ |
| Editar datos básicos de empresa | ✅ | ❌ | ❌ |
| Asignar o cambiar plan | ✅ | ❌ | ❌ |
| Fijar o modificar máximo de vehículos (licencias) | ✅ | ❌ | ❌ |
| Modificar vigencia de la suscripción | ✅ | ❌ | ❌ |
| Activar, suspender o reactivar suscripción | ✅ | ❌ | ❌ |
| Cancelar suscripción (sin borrar datos) | ✅ | ❌ | ❌ |
| Crear / editar planes y su reparto de módulos | ✅ | ❌ | ❌ |
| Crear versiones de precio (`PlanPrice`) y precios especiales por empresa | ✅ | ❌ | ❌ |
| Crear, aprobar y activar descuentos y promociones (inactivos por defecto) | ✅ | ❌ | ❌ |
| Configurar cuotas de IA y mapas | ✅ | ❌ | ❌ |
| Emitir o anular periodos de cobro; registrar o anular pagos (con motivo) | ✅ | ❌ | ❌ |
| Ver estado de pago de una empresa (al día, pendiente, vencida) | ✅ | ✅ | ❌ |
| Ver montos: periodos, pagos, MRR, ARR, ingresos y costos estimados | ✅ | ❌ | ❌ |
| Ver consumo externo (IA, mapas) por empresa | ✅ | ✅ | ❌ |
| Asociar Dueños y Administradores de una empresa (invitación) y ver quiénes son | ✅ | ❌ | ❌ |
| Gestionar cuentas de personal NautilusTech | ✅ | ❌ | ❌ |
| Ver historial de cambios de suscripción y auditoría de plataforma | ✅ | ✅ | ❌ |
| Ver datos operativos de una empresa (servicios, gastos, archivos, GPS) | 🟡¹ | 🟡¹ | — |
| Borrar empresas o datos históricos | ❌ | ❌ | ❌ |

¹ Nunca desde la consola. Solo con `SupportAccessGrant` vigente concedido por el Dueño: acceso de solo lectura al panel empresarial en "modo soporte" con banner visible, expiración y auditoría de cada consulta.

Todo cambio en la consola exige motivo (licencias, plan, precio, descuento, promoción, vigencia, estado, pago) y genera `SubscriptionChange` + `AuditEvent` de categoría LICENSE, SUBSCRIPTION o BILLING (nueva). El Soporte ve si una empresa está al día, pero no ve montos ni ingresos (mínimo privilegio, propuesta).

## 2. Nivel empresa (panel `/app/`, API y app móvil)

Roles: **OW** Dueño · **AD** Administrador empresarial · **DI** Despachador · **FI** Financiero · **CO** Conductor · **AU** Auditor · **SP** Soporte (solo con concesión).

Leyenda: ✅ permitido · 🟡 permitido con alcance limitado (ver nota) · ❌ denegado. Columna **Módulo**: el plan debe incluirlo, si no → `module_not_in_plan`.

| Recurso / acción | Módulo | OW | AD | DI | FI | CO | AU | SP |
|---|---|---|---|---|---|---|---|---|
| Empresa: ver configuración | CORE | ✅ | ✅ | ❌ | ❌ | ❌ | ✅ | 🟡¹ |
| Empresa: editar configuración y TenantSettings | CORE | ✅ | 🟡² | ❌ | ❌ | ❌ | ❌ | ❌ |
| Suscripción y licencias: ver (plan, módulos, usadas/máximas, vigencia, precio por vehículo, valor mensual estimado) | CORE | ✅ | ✅ | ❌ | 🟡 ver | ❌ | ✅ | 🟡¹ |
| Suscripción y licencias: **modificar** | — | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Solicitar cambio de plan / licencias a NautilusTech | CORE | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Usuarios: invitar / suspender / asignar roles | CORE | ✅ | 🟡³ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Dispositivos: listar / revocar | CORE | ✅ | ✅ | ❌ | ❌ | 🟡⁴ | ✅ ver | ❌ |
| Vehículos: ver | CORE | ✅ | ✅ | ✅ | ✅ | 🟡⁵ | ✅ | 🟡¹ |
| Vehículos: **registrar o reactivar** (consume licencia) | CORE | ✅ᴸ | ✅ᴸ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Vehículos: editar datos / inactivar / eliminar (libera licencia) | CORE | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Clientes, Centros de costo, Tarifas: CRUD | CORE | ✅ | ✅ | 🟡 ver | 🟡 ver | ❌ | ✅ ver | 🟡¹ |
| Conductores: CRUD | CORE | ✅ | ✅ | 🟡 ver | 🟡 ver | 🟡⁴ | ✅ ver | 🟡¹ |
| Servicios: crear / agendar (también a fecha futura) | CORE | ✅ | ✅ | ❌ ver⁹ | ❌ | ❌ | ✅ ver | ❌ |
| Servicios: ver y cambiar tarifa y «facturado sí/no» | CORE | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Servicios: asignar conductor/vehículo | CORE | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ |
| Servicios: transiciones de ejecución | CORE | ✅ | ✅ | 🟡⁶ | ❌ | 🟡⁵ | ❌ | ❌ |
| Servicios: cancelar (con motivo) | CORE | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ |
| Viaje: corregir odómetro (auditado) | CORE | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Inspección: registrar | INSPECTIONS | ❌ | ❌ | ❌ | ❌ | 🟡⁵ | ❌ | ❌ |
| Inspección: resolver hallazgo crítico | INSPECTIONS | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Gastos: crear / editar propios en borrador o pendiente | CORE | ❌ | 🟡⁷ | ❌ | 🟡⁷ | 🟡⁵ | ❌ | ❌ |
| Gastos: ver | CORE | ✅ | ✅ | ❌ | ✅ | 🟡⁵ | ✅ | 🟡¹ |
| Gastos: aprobar / rechazar (Administrador desde 16-dic-2026, pedido de Juan) | CORE | ✅ | ✅ | ❌ | ✅ | ❌ | ❌ | ❌ |
| Gastos: reversar / anular aprobado | CORE | ✅ | ✅ | ❌ | ✅ | ❌ | ❌ | ❌ |
| Base de conductores (anticipos): registrar y anular entrega (Administrador desde 16-dic-2026) | SETTLEMENTS | ✅ | ✅ | ❌ | ✅ | 🟡 ver propios | ✅ ver | ❌ |
| Liquidaciones: preparar | SETTLEMENTS | ✅ | ❌ | ❌ | ✅ | 🟡 ver propias | ✅ ver | ❌ |
| Liquidaciones: cerrar / aprobar | SETTLEMENTS | ✅ | ❌ | ❌ | 🟡⁸ | ❌ | ❌ | ❌ |
| Mapa / última posición | GPS | ✅ | ✅ | ✅ | ❌ | 🟡⁵ | ✅ | ❌ |
| Historial de recorridos | GPS | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ | ❌ |
| Geocercas: CRUD | GEOFENCES | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ ver | ❌ |
| Documentos: CRUD | DOCUMENTS | ✅ | ✅ | 🟡 ver | ❌ | 🟡 ver propios | ✅ ver | ❌ |
| Mantenimiento: CRUD | MAINTENANCE | ✅ | ✅ | 🟡 ver | 🟡 ver costos | ❌ | ✅ ver | ❌ |
| Incidentes: reportar | CORE | ✅ | ✅ | ✅ | ❌ | ✅ | ❌ | ❌ |
| Incidentes: gestionar / cerrar | CORE | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ ver | ❌ |
| Enlace pasajero: crear / revocar | PASSENGER_LINK | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ |
| Dashboard operativo | REPORTS | ✅ | ✅ | ✅ | ✅ | ❌ | ✅ | ❌ |
| Dashboard financiero / margen | REPORTS | ✅ | 🟡² | ❌ | ✅ | ❌ | ✅ | ❌ |
| Exportar Excel | REPORTS |
| Reportes avanzados (comparativos, rentabilidad por cliente y ruta, programados) | REPORTS_ADVANCED | ✅ | 🟡² | 🟡 operativos | ✅ | ❌ | ✅ | ❌ |
| Alertas de velocidad | GEOFENCES | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ ver | ❌ |
| Control de paradas por GPS (llegada y salida detectadas) | PASSENGER_LINK | ✅ | ✅ | ✅ | ❌ | 🟡⁵ | ✅ ver | ❌ |
| Detección de anomalías y recomendaciones de ahorro | ANOMALIES | ✅ | 🟡² | ❌ | ✅ | ❌ | ✅ | ❌ |
| Generación inteligente de reportes | SMART_REPORTS | ✅ | 🟡² | 🟡 operativos | ✅ | ❌ | ✅ | ❌ | ✅ | ✅ | 🟡 operativos | ✅ | ❌ | ✅ | ❌ |
| Asistente IA admin (solo lectura) | ASSISTANT | ✅ | ✅ | 🟡 operativos | ✅ | ❌ | ✅ | ❌ |
| Voz para gastos | VOICE | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ | ❌ |
| OCR de facturas | OCR | ❌ | ❌ | ❌ | 🟡⁷ | ✅ | ❌ | ❌ |
| Centro de sincronización / resolver conflictos | CORE | ✅ | ✅ | 🟡 servicios | 🟡 gastos | 🟡 propios | ✅ ver | 🟡¹ |
| Estado de cuenta con NautilusTech (periodos, pagos registrados): ver | CORE | ✅ | ❌ | ❌ | 🟡 ver | ❌ | 🟡 ver | ❌ |
| Auditoría de la empresa: consultar | CORE | ✅ | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ |
| Conceder / revocar acceso a soporte | CORE | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Acceder a Django Admin `/nt-admin/` | — | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | (solo como staff) |

Notas:
1. Soporte: solo lectura, solo con concesión vigente otorgada por el Dueño, con expiración; cada acceso queda en auditoría y el Dueño puede verlo.
2. Configurable por el Dueño (por defecto denegado para margen).
3. Dueño y Administrador invitan conductores, despachadores, finanzas y auditores. **Solo el superadministrador nombra, quita o reactiva Dueños y Administradores** (2026-11-30). El Dueño puede suspender de urgencia a un Administrador.
4. El conductor solo ve su propio perfil y sus dispositivos.
5. Solo recursos asignados al conductor (servicio con `Assignment` vigente, vehículo de esa asignación, sus propios gastos).
6. Solo para corregir en nombre del conductor, con motivo y auditado.
7. Solo si el usuario también tiene ficha de conductor o registra un gasto administrativo; nunca aprueba lo propio.
9. **Juan, 2026-12-10**: solo el Administrador (y el Dueño) agenda servicios y ve la tarifa y si están facturados. El Despachador ve la agenda, asigna, reasigna y cancela, sin valores. El conductor nunca recibe la tarifa en la app. Los reportes financieros conservan su propia regla (fila «Dashboard financiero»).
8. **Segregación de funciones**: con "doble control" activo, quien registró o aprobó todos los gastos de una liquidación no puede cerrarla solo; en empresas de una persona se permite con advertencia auditada.

ᴸ Sujeto a licencia disponible, validado en backend de forma transaccional; sin cupo → `license_limit_reached`. Solo en línea (no por sincronización).

## 3. Efecto del estado de suscripción

| Estado | Lectura y exportación | Escrituras de negocio | Sincronización push | Login |
|---|---|---|---|---|
| PRUEBA / ACTIVA | ✅ | ✅ (según rol y módulo) | ✅ | ✅ |
| PENDIENTE_PAGO (dentro del periodo de gracia) | ✅ | ✅, con banner de pago pendiente para Dueño y Financiero | ✅ | ✅ |
| VENCIDA (prueba terminada o gracia cumplida) | ✅ (según contrato) | ❌ `subscription_expired` | Eventos guardados como `held`, nunca descartados | ✅ modo lectura |
| SUSPENDIDA | ✅ (según contrato) | ❌ `subscription_suspended` | Eventos guardados como `held`, nunca descartados | ✅ modo lectura |
| CANCELADA | Exportación durante el periodo contractual de retención | ❌ | `held` hasta fin de retención | Solo Dueño, para exportar |

Reglas transversales: nadie aprueba sus propios gastos; un usuario con varios roles recibe la unión de sus permisos, pero las restricciones de segregación se aplican siempre; cambiar de empresa invalida el contexto de permisos en cliente y servidor; staff y usuarios de empresa son identidades separadas; las pruebas de Sprint 01 deben recorrer estas tablas celda por celda (pruebas parametrizadas), incluidas las combinaciones de plan y estado de suscripción.


## 4. Cambios del Sprint 05 (implementados)
El panel deja consultar los anticipos y liquidaciones ya registrados cuando la empresa pierde `SETTLEMENTS`; escribir responde 403 con el plan que los habilita. `billing.view` (Dueño, Financiero, Auditor) da acceso al estado de cuenta.

### Cambios v0.3 por el modelo comercial (ADR-024)
- **Anticipos y liquidaciones** pasan de `CORE` a `SETTLEMENTS` (Profesional en adelante), según la matriz del documento 06. Los gastos, el combustible, los peajes y la alimentación siguen en `CORE`, en todos los planes. En Esencial, el Financiero aprueba gastos, pero no registra anticipos ni liquida. Los anticipos y liquidaciones ya registrados quedan en lectura.
- **Mantenimiento preventivo** (`MAINTENANCE`) se incluye en Esencial.
- **Módulos nuevos**: `REPORTS_ADVANCED`, `ANOMALIES` y `SMART_REPORTS`. Alertas de velocidad dentro de `GEOFENCES`; control de paradas por GPS dentro de `PASSENGER_LINK`. Las paradas básicas del servicio siguen en `CORE`.
- **Estados nuevos** PENDIENTE_PAGO y VENCIDA (tabla de la sección 3). Código de error nuevo `subscription_expired`; `subscription_suspended` se mantiene.
- **Cuotas**: al agotarse una cuota con `on_exceed = BLOQUEAR`, la acción de IA responde `quota_exceeded` y ofrece la captura manual, que nunca se bloquea.
- **Pruebas**: la matriz celda por celda se amplía con plan × estado × rol para los módulos nuevos.

## 5. Reportes (Sprint 06, implementado)
| Acción | OW | AD | DI | FI | CO | AU |
|---|---|---|---|---|---|---|
| Dashboard operativo y reporte de servicios (sin dinero) | ✅ | ✅ | ✅ | ✅ | ❌ | ✅ |
| Dashboard financiero, rentabilidad y reportes avanzados | ✅ | 🟡 si el Dueño lo activa | ❌ | ✅ | ❌ | ✅ |
| Reporte de gastos | ✅ | ✅ | ❌ | ✅ | ❌ | ✅ |
| Exportar a Excel (solo lo que puede ver) | ✅ | ✅ | ✅ | ✅ | ❌ | ✅ |

## 6. Rastreo (Sprint 07, implementado)
| Acción | Módulo | OW | AD | DI | FI | CO | AU |
|---|---|---|---|---|---|---|---|
| Mapa, historial y alertas | GPS | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ |
| Crear, desactivar y eliminar geocercas | GEOFENCES | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ |
| Enviar posiciones de sus propios viajes | GPS | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ |

El conductor no ve el mapa en este sprint. El personal de NautilusTech no tiene acceso a posiciones.

## 7. Documentos, mantenimiento e incidentes (Sprint 08, implementado; todos los planes)
| Acción | OW | AD | DI | FI | CO | AU |
|---|---|---|---|---|---|---|
| Ver documentos | ✅ | ✅ | ✅ | ❌ | Los suyos y los de su vehículo | ✅ |
| Registrar, renovar y anular documentos | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ |
| Ver mantenimiento | ✅ | ✅ | ✅ sin costos | ✅ | ❌ | ✅ |
| Planes y órdenes | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ |
| Reportar incidentes | ✅ | ✅ | ✅ | ❌ | ✅ | ❌ |
| Gestionar y cerrar incidentes | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ |
| Ver todos los incidentes | ✅ | ✅ | ✅ | ❌ | Los suyos | ✅ |

## 8. Voz y lectura de facturas (Sprint 09, implementado; Inteligente AI)
Solo el Conductor, para sus propios gastos. El área financiera ve el origen del gasto, no el audio ni el texto. La lectura de facturas para Finanzas (🟡) queda pendiente.
