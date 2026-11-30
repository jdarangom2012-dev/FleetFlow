import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")
django_asgi = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402
from django.urls import path  # noqa: E402

from apps.tracking.realtime import FleetConsumer  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": django_asgi,
        # Solo orígenes propios; la identidad la da el ticket de un solo uso.
        "websocket": AllowedHostsOriginValidator(URLRouter([path("ws/fleet", FleetConsumer.as_asgi())])),
    }
)
