# Imagen de producción de FleetFlow AI: aplicación (Daphne), worker y beat de Celery usan la misma imagen.
# Construir desde la raíz del repositorio:  docker build -f deploy/Dockerfile -t fleetflow:<versión> .
# Antes, compilar la hoja de estilos del panel en el equipo:  backend/.venv/Scripts/python manage.py tailwind build
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ARG WITH_AI=0
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production

# Usuario sin privilegios: el proceso nunca corre como root.
RUN groupadd --system --gid 1001 fleetflow && useradd --system --uid 1001 --gid fleetflow --home /app fleetflow

WORKDIR /app/backend
COPY backend/requirements/ requirements/
RUN pip install --require-hashes -r requirements/base.txt \
 && if [ "$WITH_AI" = "1" ]; then pip install --require-hashes -r requirements/ai.txt; fi

COPY --chown=fleetflow:fleetflow backend/ ./
# La hoja de estilos compilada es obligatoria: sin ella el panel se ve sin diseño.
RUN test -s static/css/panel.css || (echo "Falta static/css/panel.css: ejecute 'manage.py tailwind build' antes" && exit 1)

# Carpeta de estáticos con dueño propio: el volumen compartido con Nginx hereda estos permisos.
RUN mkdir -p staticfiles && chown fleetflow:fleetflow staticfiles
USER fleetflow
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import os,sys,urllib.request as u; h=os.environ['DJANGO_ALLOWED_HOSTS'].split(',')[0].lstrip('.'); sys.exit(0 if u.urlopen(u.Request('http://127.0.0.1:8000/health/ready', headers={'Host': h}), timeout=4).status == 200 else 1)"
CMD ["daphne", "--bind", "0.0.0.0", "--port", "8000", "--proxy-headers", "config.asgi:application"]
