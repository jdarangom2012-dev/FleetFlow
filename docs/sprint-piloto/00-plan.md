# Sprint piloto: preparar la salida a producción

Aprobado por Juan el 2026-12-01 ("apruebo el sprint de piloto").

## Objetivo

Dejar FleetFlow AI lista para un piloto real con una empresa amiga (3 a 5 vehículos, 2 semanas, sin cobro),
en un servidor Linux propio con Docker Compose y Nginx, sin contratar nada todavía. Todo lo que cueste dinero
se entrega como cotización para que NautilusTech decida.

## Alcance

| # | Entregable | Cómo se prueba |
|---|---|---|
| 1 | Configuración de producción endurecida: secretos obligatorios, HTTPS, cookies seguras, HSTS, orígenes CSRF, hosts permitidos, sin modo de desarrollo, sin contraseña de demostración | `manage.py check --deploy` sin avisos y pruebas de configuración en pytest |
| 2 | Contenedores de producción: aplicación (Daphne, HTTP y WebSocket), tareas (Celery worker y beat), Nginx con TLS, PostgreSQL + PostGIS, Redis y almacenamiento de archivos compatible con S3 | La pila completa arranca en el equipo local con un certificado de prueba y responde `/health/ready` por HTTPS |
| 3 | Copias de seguridad automáticas de la base de datos y de los archivos, con retención, y restauración probada | Se borra una base de pruebas, se restaura la copia y se comparan los conteos de tablas |
| 4 | Correo real por SMTP (proveedor por definir) y alertas de errores por correo a NautilusTech; registros en formato JSON con identificador de solicitud | Pruebas con el backend de correo de pruebas; error forzado que genera el correo de alerta |
| 5 | Prueba de carga con el tamaño del piloto multiplicado por 10 (50 vehículos enviando GPS y 10 personas en el panel) | Informe con tiempos p50, p95 y errores |
| 6 | App Android firmada con llave propia, solo HTTPS | La compilación de producción rechaza `http://`; la llave queda fuera de Git |
| 7 | Cotizaciones de servidor, dominio, correo y monitoreo (sin contratar) | Tabla con precios en COP y fuentes |
| 8 | Guía del piloto: instalación, alta de la empresa, capacitación, soporte, criterios de éxito y salida | Revisión de Juan |

## Decisiones técnicas propuestas (ADR-029)

- **Servidor de aplicación:** Daphne, que ya es dependencia del proyecto. Atiende HTTP y WebSocket con una sola pieza,
  sin agregar paquetes nuevos.
- **Archivos estáticos:** los entrega Nginx desde un volumen (`collectstatic`), sin paquetes nuevos.
- **Archivos privados:** SeaweedFS en el mismo servidor durante el piloto (código abierto, sin costo, compatible con
  S3). El cambio a Azure Blob o S3 queda listo por variables de entorno (ADR-023).
- **Correo:** SMTP estándar de Django configurado por variables de entorno. El proveedor se elige con la cotización.
- **Alertas de errores:** correo a los administradores de NautilusTech con el manejador incluido en Django, y registro
  JSON. No se contrata Sentry ni otro servicio de pago.
- **Copias de seguridad:** `pg_dump` diario en formato propio de PostgreSQL más copia de los archivos, con retención de
  14 días en el servidor. La copia fuera del servidor (otro proveedor) queda en la cotización.

## Descargas que necesitan autorización

Según el contrato del proyecto, no descargo nada sin autorización:

- Imagen `python:3.12-slim-bookworm` (base de la aplicación, unos 50 MB).
- Imagen `nginx:1.28-alpine` (unos 20 MB).
- Las imágenes de PostGIS, Redis y SeaweedFS ya están en el equipo.

- Al construir la imagen se instalan desde PyPI las librerías ya fijadas en `requirements/base.txt`. No se agregan
  paquetes de Python nuevos. Los motores de voz y facturas (ADR-028) quedan fuera de la imagen del piloto; se
  activan con `--build-arg WITH_AI=1` cuando una empresa del Plan Inteligente AI entre al piloto.
- La hoja de estilos del panel se compila en el equipo antes de construir la imagen, para no descargar el
  compilador de Tailwind dentro del contenedor.

## Lo que necesita Juan

1. Autorizar las dos descargas anteriores.
2. Abrir Docker Desktop.
3. Elegir proveedor cuando lleguen las cotizaciones (nada se contrata en este sprint).

## Fuera de alcance

- Contratar servidor, dominio o correo, y desplegar en internet (requiere autorización expresa).
- iOS (se compila después en el Mac de Juan).
- Cobro real de suscripciones durante el piloto.
