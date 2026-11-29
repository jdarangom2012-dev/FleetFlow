# Sprint 00 — Matriz de permisos (RBAC) propuesta

Estado: **propuesta** · v0.2 (2026-11-28): agrega superadministración, licencias y módulos por plan. Validar con clientes piloto. Principio: **denegar por defecto**.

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
| Crear / editar planes y módulos del catálogo | ✅ | ❌ | ❌ |
| Invitar al Dueño inicial / reenviar invitación | ✅ | ❌ | ❌ |
| Gestionar cuentas de personal NautilusTech | ✅ | ❌ | ❌ |
| Ver historial de cambios de suscripción y auditoría de plataforma | ✅ | ✅ | ❌ |
| Ver datos operativos de una empresa (servicios, gastos, archivos, GPS) | 🟡¹ | 🟡¹ | — |
| Borrar empresas o datos históricos | ❌ | ❌ | ❌ |

¹ Nunca desde la consola. Solo con `SupportAccessGrant` vigente concedido por el Dueño: acceso de solo lectura al panel empresarial en "modo soporte" con banner visible, expiración y auditoría de cada consulta.

Todo cambio en la consola exige motivo (licencias, plan, vigencia, estado) y genera `SubscriptionChange` + `AuditEvent`.

## 2. Nivel empresa (panel `/app/`, API y app móvil)

Roles: **OW** Dueño · **AD** Administrador empresarial · **DI** Despachador · **FI** Financiero · **CO** Conductor · **AU** Auditor · **SP** Soporte (solo con concesión).

Leyenda: ✅ permitido · 🟡 permitido con alcance limitado (ver nota) · ❌ denegado. Columna **Módulo**: el plan debe incluirlo, si no → `module_not_in_plan`.

| Recurso / acción | Módulo | OW | AD | DI | FI | CO | AU | SP |
|---|---|---|---|---|---|---|---|---|
| Empresa: ver configuración | CORE | ✅ | ✅ | ❌ | ❌ | ❌ | ✅ | 🟡¹ |
| Empresa: editar configuración y TenantSettings | CORE | ✅ | 🟡² | ❌ | ❌ | ❌ | ❌ | ❌ |
| Suscripción y licencias: ver (plan, módulos, usadas/máximas, vigencia) | CORE | ✅ | ✅ | ❌ | 🟡 ver | ❌ | ✅ | 🟡¹ |
| Suscripción y licencias: **modificar** | — | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Solicitar cambio de plan / licencias a NautilusTech | CORE | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Usuarios: invitar / suspender / asignar roles | CORE | ✅ | 🟡³ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Dispositivos: listar / revocar | CORE | ✅ | ✅ | ❌ | ❌ | 🟡⁴ | ✅ ver | ❌ |
| Vehículos: ver | CORE | ✅ | ✅ | ✅ | ✅ | 🟡⁵ | ✅ | 🟡¹ |
| Vehículos: **registrar o reactivar** (consume licencia) | CORE | ✅ᴸ | ✅ᴸ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Vehículos: editar datos / inactivar / eliminar (libera licencia) | CORE | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Clientes, Centros de costo, Tarifas: CRUD | CORE | ✅ | ✅ | 🟡 ver | 🟡 ver | ❌ | ✅ ver | 🟡¹ |
| Conductores: CRUD | CORE | ✅ | ✅ | 🟡 ver | 🟡 ver | 🟡⁴ | ✅ ver | 🟡¹ |
| Servicios: crear / editar / programar | CORE | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ ver | ❌ |
| Servicios: asignar conductor/vehículo | CORE | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ |
| Servicios: transiciones de ejecución | CORE | ✅ | ✅ | 🟡⁶ | ❌ | 🟡⁵ | ❌ | ❌ |
| Servicios: cancelar (con motivo) | CORE | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ |
| Viaje: corregir odómetro (auditado) | CORE | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Inspección: registrar | INSPECTIONS | ❌ | ❌ | ❌ | ❌ | 🟡⁵ | ❌ | ❌ |
| Inspección: resolver hallazgo crítico | INSPECTIONS | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Gastos: crear / editar propios en borrador o pendiente | CORE | ❌ | 🟡⁷ | ❌ | 🟡⁷ | 🟡⁵ | ❌ | ❌ |
| Gastos: ver | CORE | ✅ | ✅ | ❌ | ✅ | 🟡⁵ | ✅ | 🟡¹ |
| Gastos: aprobar / rechazar | CORE | ✅ | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ |
| Gastos: reversar / anular aprobado | CORE | ✅ | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ |
| Anticipos: registrar entrega | CORE | ✅ | ❌ | ❌ | ✅ | 🟡 ver propios | ✅ ver | ❌ |
| Liquidaciones: preparar | CORE | ✅ | ❌ | ❌ | ✅ | 🟡 ver propias | ✅ ver | ❌ |
| Liquidaciones: cerrar / aprobar | CORE | ✅ | ❌ | ❌ | 🟡⁸ | ❌ | ❌ | ❌ |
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
| Exportar Excel | REPORTS | ✅ | ✅ | 🟡 operativos | ✅ | ❌ | ✅ | ❌ |
| Asistente IA admin (solo lectura) | ASSISTANT | ✅ | ✅ | 🟡 operativos | ✅ | ❌ | ✅ | ❌ |
| Voz para gastos | VOICE | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ | ❌ |
| OCR de facturas | OCR | ❌ | ❌ | ❌ | 🟡⁷ | ✅ | ❌ | ❌ |
| Centro de sincronización / resolver conflictos | CORE | ✅ | ✅ | 🟡 servicios | 🟡 gastos | 🟡 propios | ✅ ver | 🟡¹ |
| Facturas de NautilusTech: ver | CORE | ✅ | ❌ | ❌ | 🟡 ver | ❌ | 🟡 ver | ❌ |
| Auditoría de la empresa: consultar | CORE | ✅ | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ |
| Conceder / revocar acceso a soporte | CORE | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Acceder a Django Admin `/nt-admin/` | — | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | (solo como staff) |

Notas:
1. Soporte: solo lectura, solo con concesión vigente otorgada por el Dueño, con expiración; cada acceso queda en auditoría y el Dueño puede verlo.
2. Configurable por el Dueño (por defecto denegado para margen).
3. El Administrador no puede asignar ni quitar el rol Dueño, ni elevarse a sí mismo.
4. El conductor solo ve su propio perfil y sus dispositivos.
5. Solo recursos asignados al conductor (servicio con `Assignment` vigente, vehículo de esa asignación, sus propios gastos).
6. Solo para corregir en nombre del conductor, con motivo y auditado.
7. Solo si el usuario también tiene ficha de conductor o registra un gasto administrativo; nunca aprueba lo propio.
8. **Segregación de funciones**: con "doble control" activo, quien registró o aprobó todos los gastos de una liquidación no puede cerrarla solo; en empresas de una persona se permite con advertencia auditada.

ᴸ Sujeto a licencia disponible, validado en backend de forma transaccional; sin cupo → `license_limit_reached`. Solo en línea (no por sincronización).

## 3. Efecto del estado de suscripción

| Estado | Lectura y exportación | Escrituras de negocio | Sincronización push | Login |
|---|---|---|---|---|
| PRUEBA / ACTIVA | ✅ | ✅ (según rol y módulo) | ✅ | ✅ |
| SUSPENDIDA | ✅ (según contrato) | ❌ `subscription_suspended` | Eventos guardados como `held`, nunca descartados | ✅ modo lectura |
| CANCELADA | Exportación durante el periodo contractual de retención | ❌ | `held` hasta fin de retención | Solo Dueño, para exportar |

Reglas transversales: nadie aprueba sus propios gastos; un usuario con varios roles recibe la unión de sus permisos, pero las restricciones de segregación se aplican siempre; cambiar de empresa invalida el contexto de permisos en cliente y servidor; staff y usuarios de empresa son identidades separadas; las pruebas de Sprint 01 deben recorrer estas tablas celda por celda (pruebas parametrizadas), incluidas las combinaciones de plan y estado de suscripción.
