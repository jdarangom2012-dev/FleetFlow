from .base import *  # noqa: F401,F403

DEBUG = True
CELERY_TASK_ALWAYS_EAGER = True  # sin worker en desarrollo local
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
