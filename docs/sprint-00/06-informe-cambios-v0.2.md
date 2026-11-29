# Informe de cambios — documentación v0.2

Fecha: 2026-11-28 · Motivo: nuevos requisitos obligatorios de `CLAUDE.md` (multiempresa, licenciamiento por cantidad de vehículos y superadministración con Django Admin + django-jazzmin). No se escribió código ni configuración.

Respaldo íntegro de la versión anterior: `D:\Obras\FleetFlow\_respaldo\docs-v0.1\` (la carpeta no está en Git todavía).

## 1. Cobertura de los 13 requisitos de CLAUDE.md

| # | Requisito | Dónde queda documentado |
|---|---|---|
| 1 | Solo el superadministrador crea empresas, asigna planes, fija máximo de vehículos, modifica licencias, activa/suspende | 01-producto (Actores, Alta), 02-matriz-rbac §1, 03-contratos-api §5, ADR-013 |
| 2 | Django Admin + Jazzmin con identidad FleetFlow AI | 02-arquitectura (Tres superficies), 04-diseno (Consola), ADR-013, manual §3 |
| 3 | Panel empresarial independiente (Django + Tailwind + HTMX) sin acceso al Admin | 02-arquitectura, 04-diseno, RBAC (fila "Acceder a Django Admin"), ADR-010 |
| 4 | Aislamiento estricto (información, usuarios, vehículos, conductores, servicios, gastos, archivos, GPS) | 01-producto, 02-arquitectura (Aislamiento), 01-modelo-datos, ADR-004, pruebas en 05 |
| 5 | Registro de vehículos hasta el límite | 01-producto (Licenciamiento), RBAC (ᴸ), contrato `POST /vehicles` |
| 6 | Validación transaccional en backend, también ante concurrencia y sync offline | 02-arquitectura (Licenciamiento), 01-modelo-datos (trigger), ADR-014, pruebas en 05 |
| 7 | Módulos según plan | 01-producto (tabla de planes), 02-arquitectura (Módulos por plan), RBAC (columna Módulo), `entitlements` en API, ADR-015 |
| 8 | Sin registro público | 01-producto (Alta), 03-datos-api, contratos (404 en `/signup`), invitaciones en modelo y OpenAPI, manual (login) |
| 9 | Auditoría de licencias, suscripciones, permisos y accesos administrativos | 03-datos-api (categorías), 01-modelo-datos (`SubscriptionChange`, `AuditEvent.category`), manual (Auditoría) |
| 10 | Suspensión sin borrar históricos ni pendientes | 01-producto (Suspensión), 02-arquitectura (estado `held`), RBAC §3, ADR-016 |
| 11 | Pruebas de aislamiento, permisos, licenciamiento y seguridad | 05-seguridad-qa-roadmap (Pruebas obligatorias y criterios transversales) |
| 12 | Actualizar documentación, modelo, contratos, manual y criterios de aceptación | Todos los archivos listados abajo |
| 13 | Pantallas de superadministración en el manual con ayudas y tooltips | `manual.html` §3: 11 pantallas de consola |

## 2. Archivos modificados

| Archivo | Cambios principales |
|---|---|
| `01-producto.md` | Niveles plataforma/empresa; actores Superadministrador y Soporte; Dueño ya no modifica facturación ni licencias; alta solo por invitación; licenciamiento, cupos y reducción de límite; módulos por plan; suspensión; tabla de planes con módulos; facturación sobre licencias contratadas |
| `02-arquitectura.md` | Tres superficies (consola, panel, API) y sus reglas; apps `licensing`, `platform_admin`, `panel`; algoritmo transaccional y trigger de licencias; verificación de módulos; suspensión con `held`; vehículos no sincronizables; Django condicionado a Jazzmin |
| `03-datos-api.md` | Entidades Plan, Module, PlanModule, Subscription, SubscriptionChange, Invitation; categorías de auditoría; vista agregada para la consola; endpoints de invitación y suscripción de solo lectura; errores de licencia/plan/suspensión |
| `04-diseno.md` | Consola Jazzmin (marca, menú, pantallas, temas, etiqueta de entorno); contador de licencias y estados en Vehículos; pantalla "Suscripción y licencias"; banner de suspensión; sin "Crear cuenta"; catálogo de ayudas de licencias |
| `05-seguridad-qa-roadmap.md` | Sección de superadministración y licencias; pruebas obligatorias de licenciamiento, módulos, suspensión, superadmin y seguridad; criterios de aceptación transversales; Sprint 01 incluye licensing y consola; nuevas decisiones pendientes |
| `manual.html` | Reescrito: 8 pantallas de app, 10 del panel (nuevas: selector de empresa, vehículos y licencias, suscripción, usuarios, empresa suspendida), 11 de la consola Jazzmin, glosario; **110 ayudas, cada una con texto propio** (antes repetían el texto de la pantalla), abribles con teclado y con tooltip; tema oscuro automático; sin recursos externos |
| `sprint-00/01-modelo-datos.md` | Módulo licensing, Invitation, separación staff/empresa, regla de cupo en Vehicle, SyncEvent `HELD`, tabla `entitlements` en móvil |
| `sprint-00/02-matriz-rbac.md` | Reescrita: matriz de plataforma (SA/SP), columna de módulo, estado de suscripción, orden de evaluación de permisos |
| `sprint-00/03-contratos-api.md`, `openapi-base.yaml` | Códigos `license_limit_reached`, `module_not_in_plan`, `subscription_suspended`, `not_syncable_offline`; estado `held`; `entitlements`; `POST /vehicles` idempotente; invitaciones; operaciones de consola (fuera de la API). OpenAPI 0.2.0 validado como YAML |
| `sprint-00/04-adr.md` | ADR-002 (Django 5.2 LTS por Jazzmin), ADR-004, ADR-010 ajustados; nuevos ADR-013 a ADR-016 |
| `sprint-00/05-plan-sprint-00.md` | Entregables y criterios de aceptación ampliados; backlog con licensing y consola en Sprint 01 |
| `sprint-00/00-informe-hallazgos.md` | Nota de compatibilidad Jazzmin/Django |

## 3. Contradicciones encontradas y cómo se resolvieron

| Contradicción (v0.1 vs. CLAUDE.md) | Resolución |
|---|---|
| El Dueño tenía "configuración, facturación" | El Dueño solo consulta suscripción y facturas y solicita cambios; modificar es exclusivo del Superadministrador |
| "Vehículo facturable activo según política" y campo `billing_active` | Eliminado; cobro sobre licencias contratadas (`max_vehicles`); el cupo se calcula por estado del vehículo |
| `Tenant.status` en el modelo | El estado vive en `Subscription`; Tenant no lo duplica |
| Suspensión: "nunca borrar datos pendientes" sin mecanismo | Estado `held` en servidor y en el dispositivo (ADR-016) |
| Django 6.1 propuesto en v0.1 de Sprint 00 vs. Jazzmin 3.0.5 (soporte declarado hasta 6.0) | Django 5.2 LTS propuesto |
| Soporte plataforma "sin acceso por defecto" vs. consola con acceso a todo | La consola solo registra modelos de plataforma; datos operativos solo con concesión del Dueño |
| Ayudas del manual repetían el texto general | Ayuda específica por elemento |
| Planes listaban funciones, no módulos verificables | Catálogo de códigos de módulo común a arquitectura, RBAC, modelo y OpenAPI (el PRD y el manual usan sus nombres en español) |

Verificación cruzada realizada: términos de estado (`held`, estados de suscripción), códigos de módulo, códigos de error, rutas (`/nt-admin/`, `/app/`, `/api/v1/`), roles y endpoints coinciden entre los 5 documentos base, los 7 de `sprint-00/` y el manual. No quedan referencias a `billing_active`, `Tenant.status` ni Django 6.1 como objetivo.

## 4. Decisiones (estado al 2026-11-29)

Juan aprobó el 2026-11-29 las decisiones 1, 2, 3, 4, 5 y 7 y el `git init` local sin remoto. La 6 y las del punto 8 siguen pendientes; ver `07-registro-decisiones.md`.

1. **Django 5.2 LTS** en lugar de 6.x por compatibilidad declarada de Jazzmin.
2. **Qué ocupa licencia**: vehículos ACTIVO o TALLER; INACTIVO o eliminado libera cupo. Alternativa: todo vehículo no eliminado ocupa cupo (evita rotar vehículos).
3. **Reducir el límite por debajo del uso**: no tocar vehículos y bloquear altas. Alternativa: obligar a inactivar antes de reducir.
4. **Suspensión con `held`** (servidor guarda y aplica al reactivar) frente a dejar los pendientes solo en los teléfonos.
5. **Reparto de módulos por plan** (tabla de `01-producto.md`), incluido Inspecciones en Esencial y Enlace pasajero en Profesional.
6. **Facturación sobre licencias contratadas**, no sobre vehículos usados.
7. **Superadministrador sin acceso a datos operativos** salvo concesión del Dueño (propuesta por seguridad y aislamiento).
8. Siguen vigentes las decisiones del informe anterior: roles múltiples por membresía, sesión web + tokens móviles, estados de paradas/viajes/anticipos/liquidaciones, `git init` local.

Fuera de `docs/`: `README.md` sigue diciendo "Documentación inicial v0.1"; no lo modifiqué porque el pedido se limitaba a `docs/`.
