# PRD — alcance y reglas
Versión 0.2 (2026-11-28). Incorpora los requisitos obligatorios de multiempresa, licenciamiento y superadministración de `CLAUDE.md`. Respaldo de v0.1 en `_respaldo/docs-v0.1/`.

## Objetivo
Mercado inicial: **Colombia, principalmente Medellín y Valle de Aburrá** (decisión de Juan, 2026-11-29). Idioma español de Colombia, moneda COP, zona horaria America/Bogota.

SaaS colombiano multiempresa para pequeñas flotas de transporte de pasajeros inicialmente; extensible a logística. Controlar servicio, gasto, ubicación y margen. Español es-CO, COP entero, zona America/Bogota configurable; persistir instantes UTC. Android e iOS; panel empresarial web responsive; consola de superadministración de NautilusTech. No es plataforma de despacho público ni rastreo antirrobo certificado.

## Niveles de acceso
Hay dos niveles separados que nunca se mezclan:

1. **Plataforma (NautilusTech)** — consola de superadministración en Django Admin con django-jazzmin, con la identidad visual de FleetFlow AI. Solo personal de NautilusTech.
2. **Empresa (cliente)** — panel empresarial web (Django + Tailwind + HTMX) y app móvil. Los usuarios de empresa **no tienen acceso** al Django Admin.

## Actores
**Plataforma**
- **Superadministrador NautilusTech**: único que crea empresas, asigna planes, fija la cantidad máxima de vehículos contratados, modifica licencias y activa o suspende suscripciones. Invita al primer Dueño de cada empresa. No ve datos operativos de las empresas (servicios, gastos, archivos, GPS) salvo mediante acceso de soporte concedido.
- **Soporte plataforma**: en la consola, solo lectura de empresas, planes y suscripciones. Sin acceso a datos operativos por defecto; acceso temporal de solo lectura, autorizado por el Dueño de la empresa y auditado.

**Empresa**
- **Dueño**: configuración de la empresa, usuarios y roles, consulta de suscripción, licencias y facturas, reportes; concede acceso de soporte. Solicita a NautilusTech cambios de plan o de licencias; no puede modificarlos.
- **Administrador empresarial**: operación y maestros; registra vehículos solo hasta el límite autorizado.
- **Despachador**: asignaciones y mapa.
- **Financiero**: anticipos, aprobación, liquidación.
- **Conductor**: únicamente vehículos/servicios asignados, gastos propios.
- **Auditor**: lectura y exportación autorizada.

Una identidad de empresa puede pertenecer a varias empresas, con selección explícita de contexto y uno o varios roles por empresa (propuesta Sprint 00, pendiente de aprobación). El Superadministrador no ve datos operativos salvo acceso de soporte concedido por el Dueño (aprobado 2026-11-29). Las cuentas de personal de NautilusTech son identidades separadas de las cuentas de empresa.

## Alta de empresas y usuarios
- **No existe registro público autónomo de empresas** ni de usuarios. No hay pantalla ni endpoint de "crear cuenta".
- Flujo: el Superadministrador crea la empresa en la consola → asigna plan, cantidad máxima de vehículos y vigencia → activa la suscripción → invita al Dueño por correo (enlace de un solo uso, expiración propuesta 72 h) → el Dueño define su contraseña y MFA → el Dueño o el Administrador invitan a los demás usuarios.

## Licenciamiento y planes
- Cada empresa tiene **una suscripción vigente** con plan, estado (PRUEBA, ACTIVA, SUSPENDIDA, CANCELADA), vigencia y **cantidad máxima de vehículos contratados**.
- **Vehículos que ocupan licencia**: vehículos no eliminados en estado ACTIVO o TALLER. Un vehículo INACTIVO o eliminado libera su cupo; reactivarlo exige cupo disponible. (Aprobado 2026-11-29.)
- El Administrador empresarial solo puede registrar o reactivar vehículos si hay cupo. La validación es **del backend y transaccional**: bloqueo de la suscripción de la empresa durante la operación más una restricción en base de datos, de modo que solicitudes concurrentes, reintentos o sincronización offline nunca superen el límite.
- Los vehículos se registran y reactivan **solo en línea** desde el panel empresarial; la app móvil no crea vehículos. Cualquier intento por sincronización se rechaza con motivo visible.
- Si el Superadministrador reduce el límite por debajo del uso actual, no se desactiva ni elimina ningún vehículo: se bloquean nuevos registros y reactivaciones hasta volver al límite, y el Dueño ve un aviso. (Aprobado 2026-11-29.)
- **Los módulos disponibles dependen del plan contratado**. El backend valida el módulo en cada operación (API, panel, sincronización, tareas, exportaciones); la interfaz oculta o deshabilita lo no contratado, con explicación y contacto.
- Cambios de plan, límite, vigencia o estado quedan **auditados** con valor anterior, nuevo, actor, motivo y fecha.

## Suspensión
- La suspensión de una suscripción **no elimina** información histórica, archivos ni registros pendientes de sincronización.
- Empresa suspendida: acceso de lectura y exportación según contrato; no se permiten nuevas operaciones de negocio. Los eventos pendientes que lleguen por sincronización se conservan en el servidor (se reciben, no se pierden) y se aplican o revisan al reactivar, según `02-arquitectura.md`.
- Reactivar restablece el acceso sin pérdida de datos. Cancelar inicia el proceso contractual de retención y entrega de datos; nunca un borrado inmediato.

## Flujo operativo
Cliente → reserva (origen/destino, horario, pasajeros mínimos necesarios, tarifa, referencia) → asignación conductor/vehículo sin solapamientos → inspección → salida → recogida → llegada → cierre → liquidación → aprobación. Estados BORRADOR, PROGRAMADO, ASIGNADO, EN_CAMINO, RECOGIDO, FINALIZADO, CANCELADO; transición validada en servidor; cancelación con motivo. Con varias paradas, cada parada lleva su propio estado y el servicio pasa a RECOGIDO con la primera recogida (propuesta). No cerrar si falta odómetro final o existe inspección crítica sin resolución autorizada. Odómetro final >= inicial; correcciones auditadas. Servicio puede tener paradas, viaje vacío y retorno; distancia GPS estimada separada de odómetro. Cliente recibe enlace temporal revocable solo para su servicio (requiere módulo de GPS en el plan); ETA opcional, nunca inventada.

## Finanzas
Categorías combustible, peajes, alimentación, parqueadero, hospedaje, lavado, lubricantes, repuestos, otros; valor positivo, moneda COP, fecha original, vehículo, conductor, servicio opcional, proveedor, comprobante opcional según política, notas. Combustible: tipo, galones/litros, odómetro, tanque lleno opcional. Gastos BORRADOR (solo en el dispositivo, propuesta)/PENDIENTE/APROBADO/RECHAZADO/ANULADO; motivo obligatorio al rechazar/anular; no editar aprobado, reversar y reemplazar; nadie aprueba sus propios gastos. Anticipo entregado menos gastos aprobados = saldo a devolver (negativo = reembolso); no contar anticipo como costo. Separar flujo de caja de costo devengado; combustible comprado no equivale a consumido. Margen = ingreso reconocido menos costos directos y asignaciones explícitas de mantenimiento/depreciación; mostrar cobertura de datos y margen estimado; porcentaje nulo si ingreso cero. Evitar doble conteo de costos compartidos; regla de asignación configurable por km o servicio. Exportación Excel con filtros y totales reconciliables. Duplicados de factura sugeridos, no borrados automáticamente.

## Operación y seguridad
Maestros clientes, vehículos (placa única por empresa, tipo, capacidad, estado; sujetos a licencia), conductores, centros de costo, categorías, tarifas. Documentos SOAT, revisión técnico-mecánica y licencias con fecha y alertas configurables 30/15/7 días; no afirmar validez legal automáticamente. Inspección configurable: llantas, luces, frenos, fluidos, cinturones; evidencia y hallazgo crítico. Mantenimiento por fecha/km, órdenes, costo y disponibilidad; integración MotorManager futura. Incidentes con tipo, gravedad, ubicación, fotos; emergencia ofrece llamada a contacto configurado, no garantiza despacho. Notificaciones internas y push con consentimiento. No interacción de registro mientras se conduce; capturar durante parada, incluso voz. No usar GPS para sanciones automáticas. Aislamiento estricto por empresa de información, usuarios, vehículos, conductores, servicios, gastos, archivos y posiciones GPS.

## Comercial
Modelo: suscripción mensual por vehículo, facturada sobre la **cantidad de vehículos contratados** (licencias), no sobre el uso puntual. Reparto de módulos por plan **aprobado** (2026-11-29); precios todavía propuestos, pendientes de validación:

| Plan | Precio propuesto | Módulos |
|---|---|---|
| Esencial | 5.000 COP/vehículo/mes | Núcleo (servicios, gastos, anticipos, liquidaciones, offline y sincronización), inspecciones, documentos y alertas, dashboard, margen, Excel |
| Profesional | 10.000 | Esencial + GPS e historial, geocercas, mantenimiento preventivo, enlace a pasajero |
| Inteligente | 15.000 | Profesional + voz, OCR, asistente administrativo (con cuotas) |

Offline y sincronización están en todos los planes. Mínimo propuesto 25.000 COP empresa/mes, por validar. Medir costos reales antes de fijar precio. Historial de cambios de plan y licencias, facturas sin cobro duplicado. Suspensión por mora con acceso de lectura/exportación según contrato, nunca borrar datos pendientes. Piloto con 5–10 empresas entrevistadas, una flota real, consentimiento y métricas de uso.
