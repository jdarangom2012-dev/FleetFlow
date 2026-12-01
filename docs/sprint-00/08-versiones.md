# Sprint 00 — Verificación de versiones y compatibilidad

Fecha: 2026-11-29. Fuente: índices públicos de PyPI y npm, y los metadatos de cada paquete (clasificadores Django declarados, `Requires-Dist`, y `bundledNativeModules.json` de Expo 58.1.0). No se instaló nada en el sistema.

## Backend (Python 3.12)

| Paquete | Última estable | Soporte Django declarado | Versión a fijar |
|---|---|---|---|
| Django | 6.1.3 | — | **5.2.x LTS** (seguridad hasta abril de 2028) |
| django-jazzmin | 3.0.5 | 4.2, 5.0, 5.1, 5.2, 6.0 | 3.0.5 |
| djangorestframework | 3.18.3 | 5.2, 6.0, 6.1 | 3.18.x |
| drf-spectacular | 0.30.0 | 2.2 a 6.0 | 0.30.x |
| djangorestframework-simplejwt | 5.5.1 | 4.2 a 5.2 | 5.5.x |
| django-otp | 1.7.5 | sin clasificadores; requiere Django ≥ 4.2 | 1.7.x |
| channels / channels-redis / daphne | 4.3.2 / 4.3.0 / 4.2.3 | 4.2 a 6.0 | 4.3.x / 4.3.x / 4.2.x |
| celery / redis (cliente) | 5.7.0 / 8.2.0 | — | 5.7.x / según la versión que requiera Celery |
| psycopg | 3.3.9 | — | 3.3.x (binario) |
| django-htmx | 1.29.0 | 5.2, 6.0, 6.1 | 1.29.x |
| django-tailwind-cli | 4.10.0 | 4.2, 5.2, 6.0, 6.1 | 4.10.x |
| django-storages | 1.14.6 | declara hasta 5.1; requiere Django ≥ 3.2 | 1.14.x (**verificar en CI con 5.2**) |
| django-environ | 0.14.0 | 2.2 a 6.0 | 0.14.x |
| argon2-cffi | 25.1.0 | — | 25.1.x |
| pytest / pytest-django | 9.2.0 / 4.14.0 | 5.2, 6.0 | 9.2.x / 4.14.x |
| gunicorn / uvicorn | 27.0.1 / 0.55.0 | — | producción (Sprint 10) |

**Conclusión:** Django 5.2 LTS es la única versión soportada a la vez por Jazzmin, DRF, simplejwt, pytest-django y drf-spectacular. Django 6.1 queda descartado por Jazzmin. Simplejwt declara soporte solo hasta 5.2, lo que es otra razón para no subir a 6.x.

## Móvil (Expo SDK 58.1.0)

Versiones alineadas con `bundledNativeModules.json` de Expo 58.1.0. Se instalan con `npx expo install` para que Expo elija la versión compatible.

| Paquete | Versión |
|---|---|
| react-native / react | 0.88.1 / **19.3.0** (no 19.3.1) |
| expo-sqlite | ~58.0.18 |
| expo-location / expo-task-manager | ~58.0.23 / ~58.0.14 |
| expo-secure-store | ~58.0.3 |
| @react-native-community/netinfo | 12.0.1 |
| jest-expo | ~58.0.16 |
| @testing-library/react-native | 14.1.x |
| react-native-maps (Google Maps SDK) | 1.29.x, la que fije `npx expo install` para el SDK 58 (requiere development build) |
| TypeScript | la que fije la plantilla de Expo 58 (no 7.0 sin validar) |

## Web

| Paquete | Versión |
|---|---|
| tailwindcss | 4.3.x mediante el binario standalone que gestiona django-tailwind-cli |
| htmx.org | 2.0.11, servido como archivo local (sin CDN, por CSP) |
| maplibre-gl | 5.24.1 (BSD-3), archivo local, compilación CSP con su worker (Sprint 07) |
| @googlemaps/js-api-loader | 2.1.x (`@types/google.maps` 3.67) |
| @playwright/test | 1.65.x (pruebas E2E del panel y de la consola) |

## IA (Sprint 09)

| Componente | Versión |
|---|---|
| faster-whisper / av / ctranslate2 | 1.2.1 / 16.1.0 / la de `ai.txt` |
| rapidocr / onnxruntime | 3.10.0 / 1.32.0 |
| Modelo de voz | Systran/faster-whisper-small, revisión 536b0662 (MIT) |
| Modelo de lectura | monkt/paddleocr-onnx, revisión 7b02d0a3, detección v3 y latino v5 (Apache 2.0) |
| expo-audio | ~58.0.12 |

## Infraestructura

| Componente | Versión |
|---|---|
| PostgreSQL + PostGIS | imagen `postgis/postgis:16-3.5` (coincide con el PostgreSQL 16 nativo del equipo) |
| Redis | `redis:7-alpine` |
| SeaweedFS (S3 de desarrollo, reemplaza MinIO por ADR-023) | 4.55, fijada por digest sha256:7ca46aea… en docker-compose.yml |
| Nginx | `nginx:stable-alpine` (Sprint 10) |

Las versiones se fijan con lockfiles: `requirements/*.txt` generados con hashes (pip-tools) y `package-lock.json`. Cualquier cambio de versión mayor requiere un ADR.

Sprint 06: se agregó `openpyxl` 3.1.5 (exportación a Excel), fijada con hashes en `requirements/`.
