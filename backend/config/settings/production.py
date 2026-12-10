"""Producción (piloto y clientes). Todo secreto llega por variables de entorno; si falta algo, no arranca.

Nginx termina TLS y reenvía `X-Forwarded-Proto`. Ver docs/sprint-piloto y ADR-029.
"""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False
FF_ENVIRONMENT = "production"
DEMO_PASSWORD = ""  # los datos de demostración nunca usan contraseñas fijas en producción
CELERY_TASK_ALWAYS_EAGER = False

# --- Secretos y hosts obligatorios -------------------------------------------------------------------------------
SECRET_KEY = env("DJANGO_SECRET_KEY")
if len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 10 or SECRET_KEY.startswith("django-insecure") or "cambiar" in SECRET_KEY.lower():
    raise ImproperlyConfigured("DJANGO_SECRET_KEY débil: genere una de al menos 50 caracteres aleatorios.")

ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])
if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS debe listar los dominios reales, sin comodín '*'.")
CSRF_TRUSTED_ORIGINS = [f"https://{h.lstrip('.')}" for h in ALLOWED_HOSTS]

ADMIN_URL = env("ADMIN_URL")  # obligatorio y distinto del valor de desarrollo
if ADMIN_URL.strip("/") in {"admin", "nt-admin"}:
    raise ImproperlyConfigured("ADMIN_URL debe ser una ruta propia, no 'admin/' ni 'nt-admin/'.")

# Archivos privados: siempre en almacenamiento S3 compatible (el contenedor no guarda archivos en disco).
if not STORAGES["default"]["BACKEND"].endswith("S3Storage"):  # noqa: F405
    raise ImproperlyConfigured("Definir S3_ENDPOINT_URL, S3_ACCESS_KEY, S3_SECRET_KEY y S3_BUCKET.")
STORAGES["default"]["OPTIONS"]["bucket_name"] = env("S3_BUCKET")  # noqa: F405 - obligatorio, sin el valor de desarrollo

# --- HTTPS y cookies ----------------------------------------------------------------------------------------------
SECURE_SSL_REDIRECT = True
SECURE_REDIRECT_EXEMPT = [r"^health/"]  # chequeo interno del contenedor, sin datos
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = False  # la lista de precarga es difícil de deshacer; se decide después del piloto
SILENCED_SYSTEM_CHECKS = ["security.W021"]  # decisión anterior, documentada en ADR-029
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_NAME = "__Host-sessionid"  # el navegador exige HTTPS, ruta / y sin dominio
CSRF_COOKIE_NAME = "__Host-csrftoken"

CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": env("REDIS_URL")}}

# --- Correo y alertas ---------------------------------------------------------------------------------------------
# EMAIL_MODE=smtp (clientes) o consola (pruebas sin proveedor de correo: cada mensaje queda en el registro del
# contenedor web y se lee con `docker compose logs web`). Ver docs/sprint-piloto/05-azure-sin-dominio.md.
EMAIL_MODE = env("EMAIL_MODE", default="smtp")
if EMAIL_MODE == "consola":
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
elif EMAIL_MODE == "smtp":
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = env("EMAIL_HOST")
    EMAIL_PORT = env.int("EMAIL_PORT", default=587)
    EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
    EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
    EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=EMAIL_PORT == 587)
    EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", default=EMAIL_PORT == 465)
else:
    raise ImproperlyConfigured("EMAIL_MODE debe ser 'smtp' o 'consola'.")
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL")
SERVER_EMAIL = env("SERVER_EMAIL", default=DEFAULT_FROM_EMAIL)
EMAIL_SUBJECT_PREFIX = "[FleetFlow AI] "
# Alertas de errores: correos de NautilusTech separados por coma.
ADMINS = [(a, a) for a in env.list("FF_ALERT_EMAILS", default=[])]

# --- Registros JSON y alertas por correo ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_id": {"()": "apps.core.logging.RequestIdFilter"},
        "require_debug_false": {"()": "django.utils.log.RequireDebugFalse"},
    },
    "formatters": {"json": {"()": "apps.core.logging.JsonFormatter"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "json", "filters": ["request_id"]},
        # Sin encabezados, cookies ni datos de la solicitud: solo el error, la ruta y su identificador.
        "mail_admins": {
            "()": "apps.core.logging.AlertEmailHandler",
            "filters": ["require_debug_false", "request_id"],
        },
    },
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
    "loggers": {
        "django.request": {"handlers": ["console", "mail_admins"], "level": "ERROR", "propagate": False},
        "django.security": {"handlers": ["console", "mail_admins"], "level": "ERROR", "propagate": False},
        "celery": {"handlers": ["console", "mail_admins"], "level": "INFO", "propagate": False},
        "apps": {"handlers": ["console", "mail_admins"], "level": "INFO", "propagate": False},
    },
}
