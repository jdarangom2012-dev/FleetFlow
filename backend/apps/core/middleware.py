import time
import uuid

from django.conf import settings
from django.contrib.auth import logout

from . import context
from .logging import reset_request_id, set_request_id

CSP = "; ".join(
    [
        "default-src 'self'",
        "img-src 'self' data:",
        "style-src 'self' 'unsafe-inline'",
        "script-src 'self' 'unsafe-inline'",
        "font-src 'self' data:",
        "connect-src 'self'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
    ]
)


class RequestIdMiddleware:
    """Asigna un `request_id` a cada solicitud (errores RFC 7807 y auditoría)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get("X-Request-ID", "")
        request.request_id = incoming if 8 <= len(incoming) <= 64 and incoming.isalnum() else uuid.uuid4().hex
        token = set_request_id(request.request_id)
        try:
            response = self.get_response(request)
        finally:
            reset_request_id(token)
        response["X-Request-ID"] = request.request_id
        return response


def map_csp() -> str:
    """CSP de las páginas con mapa: teselas del servidor configurado, worker local y WebSocket propio."""
    from urllib.parse import urlparse

    tiles = urlparse(settings.MAP_TILES_URL)
    host = f"{tiles.scheme}://{tiles.netloc}" if tiles.netloc else ""
    return (
        CSP.replace("img-src 'self' data:", f"img-src 'self' data: blob: {host}".rstrip())
        .replace("connect-src 'self'", f"connect-src 'self' {host}".rstrip())
        .replace("font-src", "worker-src 'self'; font-src", 1)
    )


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Content-Security-Policy", CSP)
        response.setdefault("Permissions-Policy", "geolocation=(), camera=(), microphone=()")
        response.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        return response


def is_platform_path(path: str) -> bool:
    return path.startswith("/" + settings.ADMIN_URL)


class DbContextMiddleware:
    """Fija el contexto de BD de la solicitud y lo limpia siempre al terminar.

    - Consola (`/nt-admin/`): alcance `platform` solo para staff verificado con MFA;
      cierra la sesión tras 30 min de inactividad.
    - Resto: identidad del usuario (para ver sus propias membresías). La empresa activa
      la fijan el panel (`panel.decorators.tenant_required`) y la API (`api.views.TenantAPIView`).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        context.clear_context()
        try:
            user = getattr(request, "user", None)
            if user is not None and user.is_authenticated:
                if is_platform_path(request.path):
                    if user.is_staff:
                        self._enforce_idle_timeout(request)
                        if request.user.is_authenticated and user.is_verified():
                            context.set_context(scope="platform", user_id=user.pk)
                else:
                    context.set_context(user_id=user.pk)
            return self.get_response(request)
        finally:
            context.clear_context()

    @staticmethod
    def _enforce_idle_timeout(request):
        now = int(time.time())
        last = request.session.get("ff_platform_seen", now)
        if now - last > settings.PLATFORM_SESSION_IDLE_SECONDS:
            logout(request)
            return
        request.session["ff_platform_seen"] = now
