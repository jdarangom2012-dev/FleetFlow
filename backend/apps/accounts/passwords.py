"""Cambio y recuperación de contraseña de cuentas de empresa.

Nadie ve ni escribe la contraseña de otra persona: NautilusTech solo envía un enlace de un solo uso, válido una hora.
La verificación en dos pasos se conserva: el enlace no la evita. Las cuentas internas no usan este flujo.
"""

from __future__ import annotations

from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from apps.audit import services as audit
from apps.audit.models import Category, Scope

from .models import User


def reset_url(user: User, request) -> str:
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    return request.build_absolute_uri(reverse("panel:password-reset", args=[uid, default_token_generator.make_token(user)]))


def find_user(uid: str, token: str) -> User | None:
    try:
        user = User.objects.filter(pk=force_str(urlsafe_base64_decode(uid)), is_active=True, is_staff=False).first()
    except (ValueError, TypeError, OverflowError, UnicodeDecodeError):
        return None
    except Exception as exc:  # un uid que no es UUID
        if exc.__class__.__name__ == "ValidationError":
            return None
        raise
    return user if user is not None and default_token_generator.check_token(user, token) else None


def send_link(user: User, *, request, actor=None, tenant_id=None) -> str:
    """Envía el enlace por correo. Devuelve la dirección solo para mostrarla en desarrollo."""
    url = reset_url(user, request)
    send_mail(
        subject="Cambia tu contraseña de FleetFlow AI",
        message=(
            f"Usa este enlace en la próxima hora para crear una contraseña nueva:\n{url}\n\n"
            "Si no lo pediste, ignóralo: tu contraseña no cambia."
        ),
        from_email=None,
        recipient_list=[user.email],
    )
    audit.record(
        category=Category.PERMISSION,
        action="Enlace de contraseña enviado",
        request=request,
        actor=actor,
        tenant_id=tenant_id,
        scope=Scope.PLATFORM,
        obj=user,
    )
    return url


@transaction.atomic
def change(user: User, new_password: str, *, request=None) -> None:
    """Guarda la nueva y cierra las demás sesiones: web (por el hash de sesión) y celulares (tokens)."""
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    validate_password(new_password, user=user)
    user.set_password(new_password)
    user.save(update_fields=["password"])
    for tok in OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True):
        BlacklistedToken.objects.get_or_create(token=tok)
    audit.record(category=Category.AUTH, action="Contraseña cambiada", request=request, actor=user, scope=Scope.PLATFORM, obj=user)
