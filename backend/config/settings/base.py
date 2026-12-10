"""Configuración común de FleetFlow AI. Los secretos llegan solo por variables de entorno."""

from datetime import timedelta
from pathlib import Path

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parent.parent.parent  # backend/
REPO_DIR = BASE_DIR.parent

env = environ.Env()
environ.Env.read_env(REPO_DIR / ".env", overwrite=False)

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
ADMIN_URL = env("ADMIN_URL", default="nt-admin/")

INSTALLED_APPS = [
    "daphne",  # runserver ASGI (WebSocket) en desarrollo
    "jazzmin",  # debe ir antes de django.contrib.admin
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "django_htmx",
    "django_tailwind_cli",
    # Apps de FleetFlow
    "apps.core",
    "apps.accounts",
    "apps.tenancy",
    "apps.licensing",
    "apps.billing",
    "apps.audit",
    "apps.fleet",
    "apps.dispatch",
    "apps.inspections",
    "apps.expenses",
    "apps.reports",
    "apps.tracking",
    "apps.sync",
    "apps.incidents",
    "apps.documents",
    "apps.maintenance",
    "apps.ai",
    "apps.platform_admin",
    "apps.panel",
    "apps.api",
]

MIDDLEWARE = [
    "apps.core.middleware.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "apps.core.middleware.DbContextMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.panel.context_processors.panel",
            ],
        },
    },
]

DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["ATOMIC_REQUESTS"] = True
DATABASES["default"]["CONN_MAX_AGE"] = 0
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
# Verificación en dos pasos de las empresas: opcional por decisión de Juan (2026-11-30). True la exige a los roles
# de MFA_REQUIRED_ROLES. Para el personal de NautilusTech es obligatoria siempre.
COMPANY_MFA_REQUIRED = env.bool("COMPANY_MFA_REQUIRED", default=False)
AUTHENTICATION_BACKENDS = ["apps.accounts.backends.UsernameOrEmailBackend"]
# Enlace privado para descargar la app (APK del piloto o tienda). Va en el mensaje de WhatsApp con los datos de acceso.
APP_DOWNLOAD_URL = env("FF_APP_DOWNLOAD_URL", default="")
DEMO_PASSWORD = env("FF_DEMO_PASSWORD", default="")  # solo datos_demo en desarrollo
LOGIN_URL = "panel:login"

LANGUAGE_CODE = "es-co"
TIME_ZONE = "America/Bogota"
USE_I18N = True
USE_TZ = True  # instantes en UTC en la base de datos

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
TAILWIND_CLI_SRC_CSS = "static_src/tailwind.css"
TAILWIND_CLI_DIST_CSS = "css/panel.css"

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# Archivos privados (comprobantes): S3 compatible (SeaweedFS en desarrollo; Azure Blob o S3 en producción, ADR-023).
# Nunca públicos: se descargan a través del backend con verificación de permisos.
MEDIA_ROOT = BASE_DIR / "media"
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
S3_ENDPOINT_URL = env("S3_ENDPOINT_URL", default="")
if S3_ENDPOINT_URL and env("S3_ACCESS_KEY", default=""):
    STORAGES = {
        "default": {
            "BACKEND": "storages.backends.s3.S3Storage",
            "OPTIONS": {
                "endpoint_url": S3_ENDPOINT_URL,
                "bucket_name": env("S3_BUCKET", default="fleetflow-dev"),
                "access_key": env("S3_ACCESS_KEY"),
                "secret_key": env("S3_SECRET_KEY"),
                "default_acl": "private",
                "querystring_auth": True,
                "file_overwrite": False,
                "addressing_style": "path",
                "signature_version": "s3v4",
                "region_name": "us-east-1",
            },
        },
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
else:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }

# Sesiones y cookies
PASSWORD_RESET_TIMEOUT = 60 * 60  # enlace de contraseña: una hora
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 8
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

# Consola de superadministración: sesión corta (30 min de inactividad)
PLATFORM_SESSION_IDLE_SECONDS = 30 * 60

# Login: intentos fallidos antes del bloqueo temporal
LOGIN_MAX_ATTEMPTS = 5
LOGIN_LOCKOUT_SECONDS = 15 * 60

# Invitaciones
INVITATION_TTL_HOURS = 72

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.core.errors.problem_exception_handler",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.CursorPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_THROTTLE_RATES": {"login": "10/min", "anon": "60/min"},
}
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "sub",
}
SPECTACULAR_SETTINGS = {
    "TITLE": "FleetFlow AI API",
    "VERSION": "0.2.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
}

from .jazzmin import JAZZMIN_SETTINGS, JAZZMIN_UI_TWEAKS  # noqa: E402,F401

FF_ENVIRONMENT = env("DJANGO_ENV", default="development")

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            # redis-py corta toda lectura a los 5 s, justo lo que espera channels_redis: sin este margen, un canal
            # quieto se desconecta solo (test_canal_quieto_no_se_desconecta).
            "hosts": [{"address": env("REDIS_URL", default="redis://127.0.0.1:6380/0"), "socket_timeout": 30}],
            "capacity": 500,
            "expiry": 30,
        },
    }
}
# Mapa (ADR-018 y ADR-026): MapLibre. Las teselas públicas de OSM son solo para desarrollo; producción usa las propias.
MAP_TILES_URL = env("MAP_TILES_URL", default="https://tile.openstreetmap.org/{z}/{x}/{y}.png")
MAP_ATTRIBUTION = env("MAP_ATTRIBUTION", default="© OpenStreetMap contributors")

# Voz y lectura de facturas (ADR-028). null = sin motor: la captura manual sigue igual.
AI_STT_PROVIDER = env("AI_STT_PROVIDER", default="null")
AI_OCR_PROVIDER = env("AI_OCR_PROVIDER", default="null")
AI_MODELS_DIR = env("AI_MODELS_DIR", default=str(BASE_DIR / ".models"))

CELERY_BROKER_URL = env("REDIS_URL", default="redis://127.0.0.1:6380/0")
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)
CELERY_TASK_SERIALIZER = "json"
CELERY_TIMEZONE = "America/Bogota"
CELERY_BEAT_SCHEDULE = {
    "ai-requeue": {"task": "ai.requeue", "schedule": 60.0},
    "ai-purge": {"task": "ai.purge", "schedule": crontab(hour=3, minute=30)},
    "tracking-daily": {"task": "tracking.daily", "schedule": crontab(hour=3, minute=0)},
    "billing-daily": {"task": "billing.run_daily", "schedule": crontab(hour=2, minute=15)},  # 2:15 a. m. en Colombia
    "dispatch-reminders": {"task": "dispatch.send_reminders", "schedule": 300.0},  # correo 24 h y 3 h antes
    "core-check-backups": {"task": "core.check_backups", "schedule": crontab(hour=7, minute=0)},
}
# Carpeta de copias de seguridad que la tarea diaria revisa (solo lectura). Vacía = no se revisa (desarrollo).
BACKUP_STATUS_DIR = env("BACKUP_STATUS_DIR", default="")
BACKUP_MAX_AGE_HOURS = 26

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
