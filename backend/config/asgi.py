import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")
# Los WebSockets (Channels) se agregan en el Sprint 06.
application = get_asgi_application()
