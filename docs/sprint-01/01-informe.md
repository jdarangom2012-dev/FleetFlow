# Sprint 01 — Informe de entrega

Fecha: 2026-11-29 · Estado: **listo para revisión de Juan**. Todo está en Git local; no se hizo push ni despliegue.

## Resultado
- Proyecto Django 5.2 LTS con aislamiento multiempresa en tres capas. La base de datos impide ver o escribir datos de otra empresa aunque falle el código.
- Cuentas solo por invitación; no hay registro público.
- Roles múltiples y licenciamiento: planes, módulos, suscripción y cupos transaccionales.
- Consola Django Admin + Jazzmin con la marca FleetFlow AI y MFA obligatorio.
- API de autenticación móvil.
- Panel empresarial con Tailwind + HTMX y temas claro, oscuro y automático.
- Auditoría de solo inserción.

## Pruebas y evidencias
| Suite | Resultado | Cómo ejecutarla |
|---|---|---|
| Backend: pytest + pytest-django sobre PostgreSQL real | **98 pruebas en verde** | `backend\.venv\Scripts\python -m pytest` |
| Lint: ruff | Sin errores | `backend\.venv\Scripts\ruff check .` |
| Migraciones | Sin cambios pendientes (`makemigrations --check`) | — |
| E2E web: Playwright con el Chrome instalado | **13 pruebas en verde** | `cd e2e; npx playwright test --trace off` |
| Capturas reales | 21 imágenes en `evidencias/`, también en la sección 5 del manual | — |

Cobertura por requisito de CLAUDE.md:

| Requisito | Pruebas |
|---|---|
| 1, 8: solo el superadministrador crea empresas; sin registro público | `test_superadmin_crea_empresa_con_suscripcion_e_invitacion`, `test_no_existe_registro_publico` (5 rutas), `test_soporte_solo_lectura`, `test_login_sin_enlace_de_registro` |
| 2, 3: consola Jazzmin separada; los usuarios de empresa no entran | `test_usuarios_de_empresa_no_entran_a_la_consola` (Dueño, Administrador, Conductor), `test_consola_solo_registra_modelos_de_plataforma`, `test_staff_no_usa_el_panel`, E2E de la consola |
| 4: aislamiento | `test_aislamiento_rls.py` (24): RLS forzada en las 9 tablas, rol sin superusuario, SQL directo, escritura cruzada, FK compuesta, consola sin filas operativas; API: 404 entre empresas, encabezado de otra empresa |
| 5, 6: límite de vehículos transaccional | `test_solicitudes_concurrentes_no_superan_el_limite` (10 hilos, 3 cupos: exactamente 3 aceptados), `test_cupo_rechaza_al_llegar_al_limite`, `test_cupo_exige_transaccion` |
| 7: módulos por plan | `test_modulos_segun_plan` (3 planes) |
| 9: auditoría | Login fallido en la consola y en la API, cambios de licencia con antes/después y motivo, registros inmutables |
| 10: suspensión sin pérdida | `test_suspender_y_reactivar_no_borra_nada`, `test_empresa_suspendida_lee_pero_no_escribe`, E2E del banner |
| 11: seguridad | CSRF, CSP y cabeceras, bloqueo tras 5 intentos, MFA, refresh rotativo con revocación por reuso, `next` sin redirección externa, matriz RBAC parametrizada (13 casos) |
| 13: ayudas y tooltips | Ayudas por campo en la consola y en el panel (clic, teclado y hover; Escape cierra), verificadas en E2E |

## Criterios de aceptación (de `00-plan.md`)
| # | Estado |
|---|---|
| S1-01 Entorno reproducible | ✅ Compose (PostGIS 16-3.5 en 5434, Redis en 6380, MinIO); dependencias fijadas con hashes; `.env.example` sin secretos |
| S1-02 Esqueleto modular | ✅ Apps `core, accounts, tenancy, licensing, audit, platform_admin, panel, api`; settings de desarrollo, pruebas y producción; `/health/live` y `/health/ready` |
| S1-03 Aislamiento | ✅ |
| S1-04 Cuentas e invitaciones | ✅ |
| S1-05 Roles múltiples y permisos | ✅ para los recursos del sprint |
| S1-06 Licenciamiento | ✅ Servicio de cupo listo. La conexión del trigger a la tabla de vehículos se hace en el Sprint 03, cuando exista esa tabla |
| S1-07 Consola Jazzmin | ✅ |
| S1-08 Auditoría | ✅ |
| S1-09 API de autenticación | ✅ OpenAPI generado en `/api/v1/schema/` |
| S1-10 Panel base | ✅ |
| S1-11 Pruebas | ✅ |
| S1-12 Evidencias y manual | ✅ |

## Decisiones tomadas durante el sprint
- ADR-019: contexto de seguridad mediante parámetros de sesión de PostgreSQL.
- ADR-020: Jazzmin 3 (AdminLTE 4) y respuestas de error que no revierten la auditoría.
- El PostgreSQL de desarrollo usa el puerto **5434**, porque el 5433 lo usa otro proyecto del equipo (motomanager).
- Las pruebas E2E usan el Chrome ya instalado (`channel: chrome`), para no descargar navegadores.
- Los datos de la empresa (nombre, NIT, zona horaria) solo los edita NautilusTech, porque la RLS impide que la empresa escriba en su propio registro. La empresa sí edita su configuración operativa.

## Pendientes y riesgos
- **Por decidir**: facturación sobre licencias contratadas (bloquea el Sprint 10); estados de paradas, viajes, anticipos y liquidaciones (Sprints 03–04).
- **Validar en CI**: django-storages solo declara soporte hasta Django 5.1; se validará cuando se usen archivos (Sprint 04).
- **Datos de demostración**: `datos_demo` crea datos ficticios. Las credenciales quedan en `backend/.demo/` (ignorado por Git) y no se usan en producción.
- **No incluido**: app móvil (Sprint 02), vehículos (Sprint 03) y CI en un servidor (no hay remoto autorizado; las verificaciones se ejecutan localmente).
