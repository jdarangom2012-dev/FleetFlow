# Sprint 01 — Plan detallado

Inicio: 2026-11-29 · Aprobación del arranque: Juan, 2026-11-29 (backlog de `sprint-00/05-plan-sprint-00.md`).

## Objetivo
Construir la base segura del producto: proyecto Django 5.2 con aislamiento multiempresa en tres capas, cuentas por invitación sin registro público, roles múltiples, licenciamiento (planes, módulos, suscripción y cupos), consola de superadministración Django Admin + Jazzmin con marca FleetFlow AI, API de autenticación para móvil, panel empresarial base con Tailwind + HTMX y los temas claro/oscuro/automático, auditoría y suite de pruebas. **No incluye** vehículos, servicios, gastos ni GPS (Sprints 02–06).

## Alcance (historias)

| # | Historia | Criterios de aceptación |
|---|---|---|
| S1-01 | Entorno reproducible | `docker compose up` levanta PostGIS 16, Redis 7 y MinIO; la app corre con `py -3.12` en venv; `.env.example` sin secretos; dependencias fijadas con hashes |
| S1-02 | Esqueleto Django modular | Apps `core, accounts, tenancy, licensing, audit, platform_admin, panel, api`; settings separados desarrollo/pruebas/producción; `/health/live` y `/health/ready` |
| S1-03 | Aislamiento multiempresa | FK compuestas `(tenant_id, id)`; managers que exigen empresa; RLS con `FORCE ROW LEVEL SECURITY` y rol de BD no superusuario; sin contexto de empresa, las tablas empresariales devuelven 0 filas |
| S1-04 | Cuentas e invitaciones | Usuario por correo con Argon2; invitación de un solo uso (hash, 72 h); sin endpoint de registro (404); staff y usuarios de empresa son identidades separadas (restricción en BD) |
| S1-05 | Roles múltiples y permisos | `Membership` + `MembershipRole`; permisos de la matriz RBAC para los recursos del sprint; denegar por defecto |
| S1-06 | Licenciamiento | Catálogo de módulos y planes sembrado; `Subscription` única vigente por empresa; servicio `assert_module`; servicio `reserve_vehicle_slot` con bloqueo `FOR UPDATE` listo para Sprint 03; errores `module_not_in_plan`, `subscription_suspended` |
| S1-07 | Consola Jazzmin | `/nt-admin/` solo para staff con MFA; marca FleetFlow AI (logo, tokens, claro/oscuro); empresas, suscripciones, planes, invitación de Dueño, staff, accesos de soporte y auditoría; motivo obligatorio y `SubscriptionChange`; acciones suspender/reactivar con confirmación; ayudas por campo; sin modelos operativos |
| S1-08 | Auditoría | `AuditEvent` append-only (trigger que impide UPDATE/DELETE); categorías LICENSE, SUBSCRIPTION, PERMISSION, ADMIN_ACCESS, SUPPORT_ACCESS; login, logout y fallos de la consola auditados |
| S1-09 | API de autenticación | `POST /api/v1/auth/login`, `/auth/mfa/verify`, `/auth/refresh` (rotación y detección de reuso), `/auth/logout`, invitaciones, `GET /me`, `/me/tenants` con `entitlements`; errores RFC 7807 con `request_id`; OpenAPI generado |
| S1-10 | Panel empresarial base | `/app/` con login, selector de empresa, layout con sidebar, tema claro/oscuro/automático, vista "Suscripción y licencias" de solo lectura, usuarios e invitaciones; banner de suspensión; ayudas accesibles |
| S1-11 | Pruebas | Aislamiento A↔B (ID, listado, RLS directo en SQL), permisos por rol, licencias (incluida concurrencia con PostgreSQL real), superadmin (usuario de empresa no entra a la consola), seguridad (CSRF, sin registro, 404 entre empresas, cabeceras) |
| S1-12 | Evidencias y manual | Reporte de pruebas, capturas reales de consola y panel, manual actualizado, commit local |

## Fuera de alcance
App móvil (Sprint 02), vehículos y la conexión real del trigger de licencias a `fleet_vehicle` (Sprint 03, con el servicio ya listo), pagos (Sprint 10), despliegue.

## Riesgos del sprint
- Docker Desktop debe estar corriendo para PostgreSQL; sin él no hay pruebas de RLS ni de concurrencia.
- Tailwind standalone se descarga la primera vez (requiere red).
