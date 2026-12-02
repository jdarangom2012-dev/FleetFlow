# Informe del sprint de piloto

Fecha: 2026-12-01. Plan: `00-plan.md`. Decisión: ADR-029. Nada contratado ni desplegado en internet; sin push.

## Resultado

FleetFlow AI queda lista para instalarse en un servidor propio. La pila completa de producción funcionó en el equipo
de desarrollo por HTTPS (certificado de prueba): aplicación, tareas, Nginx, base de datos, Redis, archivos y copias.

| Entregable | Estado | Evidencia |
|---|---|---|
| Configuración de producción segura | Hecho | `tests/test_produccion.py` (14 pruebas); `check --deploy` sin avisos de seguridad |
| Contenedores de producción | Hecho | `deploy/`; pila arriba, `/health/ready` 200 por HTTPS, HTTP redirige a HTTPS |
| Copias y restauración | Hecho | Copia, restauración verificada, copia dañada detectada y recuperación ante desastre (abajo) |
| Correo y alertas de errores | Hecho | Pruebas de alerta sin datos de la solicitud y de aviso único; SMTP real pendiente de proveedor |
| Prueba de carga | Hecho | `evidencias/carga-*.txt` |
| App Android firmada, solo HTTPS | Hecho | apksigner: firma v2 con la llave de NautilusTech; `usesCleartextTraffic=false` |
| Cotizaciones | Hecho | `02-cotizaciones.md` (sin contratar) |
| Guía del piloto | Hecho | `01-guia-piloto.md` |

## Pruebas

- Servidor: 697 pruebas pasan (683 anteriores + 14 nuevas).
- App: 105 pruebas pasan y 1 omitida (8 nuevas de la compilación de producción).
- Verificaciones manuales en la pila local:
  - Cookies `__Host-` con `Secure`, HSTS una sola vez, CSP y `X-Request-ID` presentes.
  - Host ajeno: 400. La consola en `/nt-admin/` no existe (404); usa la ruta propia de `ADMIN_URL`.
  - Mapa en tiempo real a través de Nginx: `101 Switching Protocols` y datos en vivo con ticket. Sin ticket o desde
    otro origen: 403.
  - La aplicación se reinició con Nginx activo y siguió respondiendo (Nginx vuelve a consultar las réplicas).
  - Seguridad por empresa tras restaurar: la cuenta de la aplicación sin empresa activa ve 0 vehículos, y las
    políticas RLS siguen forzadas.

## Copias de seguridad

- Copia completa: 1,1 MB de base, 77 tablas y archivos privados, con huellas SHA-256.
- `restore.sh verificar`: "77 tablas, 32.393 filas idénticas a la copia; archivos íntegros (80 entradas)".
- Copia alterada a propósito: rechazada ("la huella no coincide: copia dañada").
- Recuperación ante desastre (`reemplazar`): la base se reemplazó, la anterior quedó renombrada y la aplicación volvió
  a responder.
- La restauración de archivos se documentó en la guía, pero no se ensayó.

## Prueba de carga

Equipo de desarrollo (Windows con Docker Desktop, todo en la misma máquina, incluido el generador de carga).
Datos ficticios: 50 vehículos en servicio.

| Escenario | Solicitudes por segundo | p95 GPS | p95 mapa | Errores |
|---|---|---|---|---|
| 10 veces el piloto: 50 vehículos con lote cada 15 s y 10 personas mirando, 5 minutos, 1 proceso | 7,5 | 328 ms | 183 ms | 0 |
| Estrés: lote cada 3 s y 30 personas, 1 minuto, 1 proceso | 13,9 | 5,3 s | 3,5 s | 0 |
| Estrés con 3 procesos | 21,6 | 3,4 s | 2,2 s | 0 |

- Memoria total de la pila durante la carga: unos 560 MB, así que un servidor de 4 GB alcanza con holgura.
- Un proceso se satura cerca de 14 solicitudes por segundo y varios procesos escalan. Quedan 2 por defecto
  (`WEB_REPLICAS`).
- El piloto de 5 vehículos genera menos de 1 solicitud por segundo.
- Repetir la prueba en el servidor real antes de clientes pagos.

## Pendiente y riesgos

1. **Contratar servidor, dominio y correo.** Juan decide con la cotización, y luego se instala con la guía.
2. **Mapa.** Las teselas públicas de OpenStreetMap no son para uso comercial (aviso `fleetflow.W001`). Definir
   OpenFreeMap (confirmar sus términos) o MapTiler antes de que la empresa use el mapa a diario.
3. **Copia fuera del servidor.** Por ahora las copias quedan en el mismo servidor. Para un piloto sin cobro se acepta.
4. **Llave de firma de la app.** Está en `D:\Obras\FleetFlow-llaves`, fuera de Git. Juan debe respaldarla.
5. **Correo real.** No se probó contra un proveedor SMTP real; se prueba al tener la cuenta.
6. **Registros de acceso de Daphne.** Salen en texto plano, no en JSON; Nginx también registra cada solicitud.

## Cambios

- `backend/config/settings/production.py`, `apps/core/{logging,checks,tasks}.py`, `apps/core/middleware.py`
  (identificador de solicitud en registros), tarea diaria `core.check_backups`.
- `preparar_almacenamiento --autoalojado` y `preparar_prueba_carga` (empresa ficticia; en producción solo con
  `FF_PERMITIR_PRUEBA_CARGA=1`).
- `deploy/` (Dockerfile, compose, Nginx, Postgres, scripts de copias y plantilla de entorno) y `.dockerignore`.
- `mobile/plugins/release.js` y `mobile/app.config.ts` (compilación de producción).
- `docs/herramientas/prueba_carga.py`, ADR-029, registro de decisiones y arquitectura.
