# Sprint 00 — Plan, alcance y criterios de aceptación

v0.2 (2026-11-28): incorpora los requisitos obligatorios de multiempresa, licenciamiento y superadministración Jazzmin.

Objetivo (según `05-seguridad-qa-roadmap.md`): inventario de entorno, ADR de stack/GPS/mapas/IA/privacidad/licenciamiento/superadministración, ERD, matriz RBAC, OpenAPI base, backlog y costos. **No se desarrollan módulos.**

## 1. Entregables y estado

| # | Entregable | Archivo | Estado |
|---|---|---|---|
| 1 | Lectura completa de CLAUDE.md, README y docs/ | — | ✅ |
| 2 | Inventario del entorno Windows | `00-informe-hallazgos.md` §2 | ✅ (Mac: no disponible) |
| 3 | Inconsistencias, vacíos y riesgos | `00-informe-hallazgos.md` §3–4 | ✅ |
| 4 | Modelo de datos / ERD | `01-modelo-datos.md` | ✅ propuesta |
| 5 | Matriz RBAC acción por acción | `02-matriz-rbac.md` | ✅ propuesta |
| 6 | Contratos API + OpenAPI base | `03-contratos-api.md`, `openapi-base.yaml` | ✅ propuesta (esquemas completos por módulo se cierran al inicio de cada sprint) |
| 7 | ADR | `04-adr.md` | ✅ 16 propuestos; 008, 009, 011 pendientes de proveedor/jurídico; 014 y 016 con decisiones [D] |
| 7b | Documentación base v0.2 (01–05) y manual con consola Jazzmin | `docs/*.md`, `docs/manual.html` | ✅ |
| 8 | Backlog y costos | este archivo §3–4 | ✅ |
| 9 | Aprobación de Juan | `07-registro-decisiones.md` | ✅ 2026-11-29 |

## 2. Criterios de aceptación del Sprint 00

- [x] Juan revisa y aprueba (o corrige) las decisiones marcadas **[D]** en el informe.
- [x] ADR-001 a ADR-007, ADR-010, ADR-012, ADR-013 y ADR-015 pasan a "Aceptado" ✅ 2026-11-29; ADR-014 y ADR-016 se aceptan tras resolver sus [D]; ADR-008, 009 y 011 quedan "Pendiente" con responsable.
- [x] Versión de Django aprobada (5.2 LTS propuesta, por compatibilidad con Jazzmin).
- [x] Reglas de licencia aprobadas: qué estados ocupan cupo, efecto de reducir el límite (la facturación sobre licencias contratadas sigue pendiente, bloquea solo el Sprint 10).
- [x] Reparto de módulos por plan aprobado (o marcado como provisional para el piloto).
- [x] Comportamiento `held` en suspensión aprobado.
- [x] Manual ilustrado v0.2 revisado, incluidas las pantallas de la consola.
- [x] Modelo de datos, matriz RBAC y convenciones API aceptados como baseline de Sprint 01.
- [x] Autorización para `git init` local (sin remoto) y primer commit con esta documentación.
- [x] No hay código funcional, secretos ni datos reales en el repositorio.

## 3. Backlog priorizado (alto nivel)

| Sprint | Alcance | Dependencias / puerta |
|---|---|---|
| 01 | Git, Docker Compose (PostGIS/Redis/MinIO), esqueleto Django, tenancy + RLS, accounts con invitaciones (sin registro público), login web/móvil, MFA, RBAC con pruebas por celda, **licensing (planes, módulos, suscripción)**, **consola Jazzmin** (crear empresa, plan, límite, vigencia, suspender/reactivar, invitar Dueño) con marca y ayudas, auditoría de licencias/suscripciones/permisos/accesos, design system, CI local, `.env.example`; pruebas de aislamiento, permisos, superadmin y seguridad | Aprobación Sprint 00 |
| 02 | App Expo (development build), SQLite cifrado, outbox, push/pull/bootstrap con `entitlements`, estado `held`, indicador y centro de sync, pruebas de desconexión/ACK perdido/72 h/suspensión | Spike SQLCipher |
| 03 | Maestros (vehículos con licencia transaccional + trigger + pruebas de concurrencia), servicios, paradas, asignación sin solapes, inspección | 01–02 |
| 04 | Gastos, combustible, evidencias, anticipos, liquidaciones | 03 |
| 05 | Dashboard, reportes, Excel reconciliable | 04 |
| 06 | GPS, mapa, historial, geocercas (pruebas físicas Android/iOS) → **piloto** | ADR-008 |
| 07–10 | Voz/OCR, documentos/mantenimiento/incidentes, enlace pasajero/asistente, billing sobre licencias contratadas/observabilidad | Feedback piloto, ADR-009/011 |

## 4. Costos a validar (no se contrata nada sin aprobación)

| Concepto | Valor conocido | Nota |
|---|---|---|
| Apple Developer Program | 99 USD/año | Obligatorio para iOS (no hay Mac; builds vía EAS) |
| Google Play Console | 25 USD único | Publicación Android |
| EAS Build (Expo) | Cotizar | Plan gratuito limitado; builds iOS en la nube |
| Tiles de mapas | Cotizar | Depende de cargas de mapa/mes |
| STT/OCR/LLM | Medir en Sprint 07 | Costo por vehículo/mes vs. precio de 15.000 COP |
| Hosting (VPS/PaaS), almacenamiento S3, backups | Cotizar | Staging en piloto |
| Pasarela de pago + facturación electrónica DIAN | Cotizar | Sprint 10 |
| Dominio y marca (registro SIC) | Cotizar | Validar nombre "FleetFlow AI" |
| Revisión jurídica (Ley 1581, contratos) | Cotizar | Antes del piloto |
| Dispositivos de prueba (Android gama media, iPhone) | Según disponibilidad | GPS no se valida en emulador |

## 5. Preparativos del equipo (los hace Juan o se autorizan)

1. Iniciar Docker Desktop y comprobar `docker info`.
2. Agregar `D:\Android\Sdk\platform-tools` al PATH (para `adb`).
3. Usar `py -3.12` en lugar de `python` (el PATH apunta a MSYS2 3.14).
4. Decidir si el PostgreSQL 16 nativo sigue activo (el plan usa 5433 en Docker para convivir).
5. Disponer de un Android físico y, para iOS, un iPhone + cuenta Apple Developer.

## 6. Próximo paso

Tras la aprobación del Sprint 00, presento el plan detallado del **Sprint 01** (tareas, migraciones, pruebas y criterios) y espero aprobación antes de escribir código.
