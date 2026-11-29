"""Auditoría de accesos (requisito 9): inicio, cierre e intentos fallidos."""

from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core.middleware import is_platform_path


def _category(request):
    return Category.ADMIN_ACCESS if request is not None and is_platform_path(request.path) else Category.AUTH


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    audit.record(
        category=_category(request),
        action="Inicio de sesión",
        request=request,
        actor=user,
        scope=Scope.PLATFORM if user.is_staff else Scope.TENANT,
    )


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is not None:
        audit.record(
            category=_category(request),
            action="Cierre de sesión",
            request=request,
            actor=user,
            scope=Scope.PLATFORM if user.is_staff else Scope.TENANT,
        )


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    label = str(credentials.get("username") or credentials.get("email") or "")[:254]
    audit.record(
        category=_category(request),
        action="Intento fallido de inicio de sesión",
        request=request,
        scope=Scope.PLATFORM,
        actor_label=label or "desconocido",
    )
