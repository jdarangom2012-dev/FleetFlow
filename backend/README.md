# FleetFlow AI · Backend (Sprint 01)

Monolito modular Django 5.2 LTS + DRF, PostgreSQL 16/PostGIS con Row Level Security, consola Django Admin + Jazzmin y panel empresarial con Tailwind + HTMX.

## Requisitos del equipo
- Python 3.12 (`py -3.12`; el `python` del PATH es MSYS2 3.14 y no se usa).
- Docker Desktop en ejecución.
- Google Chrome (lo usan las pruebas E2E, sin descargar navegadores).

## Puesta en marcha (desarrollo)
```powershell
cd D:\Obras\FleetFlow
copy .env.example .env    # completar secretos locales; .env nunca va a Git
docker compose up -d db redis
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --require-hashes -r requirements\dev.txt
$env:DJANGO_SETTINGS_MODULE="config.settings.development"
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py tailwind build
.venv\Scripts\python manage.py datos_demo      # SOLO datos ficticios; credenciales en backend\.demo\ (ignorado por Git)
.venv\Scripts\python manage.py runserver 127.0.0.1:8010
```
- Consola de superadministración: http://127.0.0.1:8010/nt-admin/ (staff + MFA).
- Panel empresarial: http://127.0.0.1:8010/app/
- API: http://127.0.0.1:8010/api/v1/ (OpenAPI en `/api/v1/schema/`).
- Crear personal real de NautilusTech: `manage.py crear_staff --email ... [--superadmin]`.

## Pruebas
```powershell
.venv\Scripts\python -m pytest            # backend (PostgreSQL real, incluye concurrencia)
.venv\Scripts\ruff check .
cd ..\e2e; npm install; npx playwright test --trace off   # E2E con el servidor en marcha
```

## Seguridad multiempresa (ADR-004)
1. FK compuestas `(tenant_id, id)`.
2. `TenantManager`: sin empresa activa, la consulta falla.
3. RLS **forzada** en PostgreSQL con el rol `fleetflow_app` (sin superusuario ni BYPASSRLS). El contexto (`app.tenant_id`, `app.user_id`, `app.scope`) lo fijan el middleware, el panel y la API, y se limpia al final de cada solicitud.

La consola de plataforma (`app.scope=platform`) no ve filas operativas de las empresas; solo contadores agregados (`ff_platform_tenant_usage`).
