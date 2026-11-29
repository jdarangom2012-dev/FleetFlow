# Seguridad, calidad y entregas
Versión 0.2 (2026-11-28). Incorpora licenciamiento, superadministración y pruebas obligatorias asociadas.

TLS, hash Argon2, MFA para personal NautilusTech (obligatorio) y administradores de empresa, rate limits login/API, refresh rotation y revocación, cookies HttpOnly/SameSite/CSRF web, CSP, CORS allowlist, validación de archivos MIME/tamaño/malware, URLs firmadas, backups cifrados. RBAC deny-by-default, aislamiento tenant en queryset, tareas, cache, objetos, WebSocket, exportaciones y pruebas; RLS como defensa adicional (ADR-004). Logs sin tokens, audio ni datos sensibles; auditoría de acceso y cambios. Política de privacidad, finalidad, autorización/base jurídica, derechos de titulares, retención y eliminación según Ley 1581/2012 y revisión jurídica colombiana; no afirmar cumplimiento certificado. Compartir GPS solo durante servicio, enlace aleatorio revocable y expiración, sin historial ni otros vehículos. Proceso de incidentes, rotación secretos, restauración probada; objetivos iniciales RPO 24h/RTO 4h sujetos a aprobación. Métricas latencia, error, cola sync, eventos retenidos por suspensión, antigüedad GPS, costo IA/vehículo, almacenamiento, batería, licencias usadas/contratadas. Alertas operativas y runbook.

## Superadministración y licencias
- Django Admin (Jazzmin) solo para personal NautilusTech: prefijo configurable, MFA obligatorio, sesión corta, rate limit, IP allowlist opcional, sin enlaces desde el panel empresarial. Usuarios de empresa siempre `is_staff=False`.
- Separación de identidades: cuentas de staff sin membresías de empresa.
- Sin registro público de empresas ni de usuarios; acceso por invitación de un solo uso con expiración; se guarda solo el hash del token.
- Validación de licencias en backend, transaccional (bloqueo de fila de suscripción + trigger de BD), también ante sincronización offline y reintentos.
- Módulos por plan validados en backend en API, panel, sync, tareas, WebSocket y exportaciones.
- Auditoría append-only de cambios de licencias, suscripciones, planes, permisos/roles y accesos administrativos (incluidos intentos fallidos), con valor anterior y nuevo y motivo.
- Suspensión sin borrado de históricos ni pendientes.

## Pruebas obligatorias
Unitarias reglas dinero/estados; integración API, tenant A no accede a B por ID/listado/export/WS/archivo/GPS; concurrencia asignaciones; reintento ACK perdido no duplica gasto; caída durante transacción, reinicio, 72h offline, cambio reloj, cursor paginado, conflicto edición, archivo incompleto, token expirado, almacenamiento lleno, cambio empresa, logout con pendientes; GPS sin red y puntos fuera de orden; iOS/Android físicos pantalla apagada y ahorro batería; voz con ruido/acento y montos ambiguos; OCR duplicado; prompt injection; permisos negados; accesibilidad teclado/lector/contraste; carga 100/1000 vehículos simulados; reconciliación Excel y dashboard; restaurar backup. No usar emulador como única evidencia GPS.

**Licenciamiento**: alta en el límite rechazada con 409; N solicitudes concurrentes con un cupo libre → exactamente una exitosa (Postgres real, no SQLite); reactivación sin cupo rechazada; reintento idempotente no consume dos cupos; intento de alta de vehículo por `/sync/push` rechazado; reducción del límite bajo el uso no modifica vehículos y bloquea altas; trigger de BD impide superar el límite aunque se salte la capa de servicio.
**Módulos por plan**: cada endpoint, vista, tarea y canal de un módulo responde `module_not_in_plan` si el plan no lo incluye; bajada de plan conserva datos en lectura.
**Suspensión**: escrituras rechazadas con `subscription_suspended`; lectura y exportación permitidas; eventos de sync quedan `held` sin pérdida; reactivación aplica los retenidos sin duplicados.
**Superadministración**: usuario de empresa (cualquier rol) no accede a `/nt-admin/` (redirige a login de staff / 403); staff sin MFA no entra; soporte no puede modificar suscripciones; la consola no expone modelos operativos; todo cambio genera AuditEvent; no hay ruta de registro público (404).
**Seguridad**: CSRF, rate limit, cabeceras CSP, IDs de otra empresa → 404, matriz RBAC celda por celda.

Objetivos piloto propuestos: cero duplicados/pérdida en pruebas, p95 API ordinaria <500ms bajo carga definida, actualización GPS online <60s en condiciones normales, medir batería y costo; no SLA comercial hasta validación.

## Sprints y puertas
00 inventario entorno Windows/Mac, Git, SDK, ADR stack/GPS/mapas/IA/privacidad/licenciamiento/superadmin, ERD, matriz RBAC, OpenAPI base, backlog y costos; no desarrollar módulos aún. 01 tenancy/auth/RBAC/login, **licensing (planes, módulos, suscripción) y consola Jazzmin de superadministración** (crear empresa, plan, límite, activar/suspender, invitar Dueño, auditoría), design system, CI, pruebas de aislamiento/permisos/superadmin; 02 mobile SQLite/outbox/pull/indicadores, estado `held` y pruebas de desconexión; 03 maestros (vehículos con validación de licencia y pruebas de concurrencia)/servicios/asignación/inspección; 04 gastos/anticipos/liquidaciones/evidencias; 05 dashboard/reportes/exportación; 06 GPS/mapa/historial/geocercas; 07 voz/OCR con confirmación; 08 documentos/mantenimiento/incidentes; 09 enlace pasajero/asistente admin; 10 billing (cobro sobre licencias contratadas)/observabilidad/piloto. Cada sprint: plan, alcance, migraciones, pruebas, capturas reales, manual actualizado (incluida la consola), demo, riesgos, commit local y aprobación. Priorizar piloto después de 06; 07–10 según feedback. No comprometer plazo sin estimación.

### Criterios de aceptación transversales (todos los sprints)
- Ningún endpoint, vista, tarea o archivo nuevo sin prueba de aislamiento entre empresas.
- Ninguna funcionalidad de un módulo sin verificación de plan en backend y prueba.
- Toda acción administrativa nueva con AuditEvent y prueba.
- Toda pantalla nueva (app, panel o consola) con ayudas contextuales, estados vacíos/error/carga y sección en el manual.

## Decisiones pendientes
Validar nombre/dominio, clientes piloto, precios/cuotas/mínimo, facturación sobre licencias contratadas, políticas de facturación e impuestos, proveedor IA/push/pagos (mapas: Google Maps Platform aprobado en ADR-018; falta autorizar la activación de facturación y revisar los términos para seguimiento de flota), retención legal, permisos por rol detallados con cliente, reglas contables, dispositivos objetivo, infraestructura y presupuesto. Decisiones ya aprobadas (Django 5.2 LTS, regla de cupo, reducción del límite, `held`, módulos por plan, superadministrador sin datos operativos) en `sprint-00/07-registro-decisiones.md`. Matriz RBAC acción por acción y contratos OpenAPI en `sprint-00/`; este documento es baseline, no especificación certificada ni exhaustividad garantizada. Registrar cada decisión con fecha, alternativas, consecuencias y responsable.
