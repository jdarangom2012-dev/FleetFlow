"""Cambio y recuperación de contraseña de cuentas de empresa.

El superadministrador puede asignar una contraseña temporal, que la persona debe cambiar al entrar, o enviar un enlace
de un solo uso válido una hora. Nadie ve la contraseña definitiva.
La verificación en dos pasos se conserva: el enlace no la evita. Las cuentas internas no usan este flujo.
"""

from __future__ import annotations

from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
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
    if not user.email:
        raise ValidationError("La cuenta no tiene correo.")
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
def assign_temporary(user: User, password: str, *, actor, tenant_id, request=None, scope=Scope.PLATFORM, generated=False) -> None:
    """Contraseña temporal puesta por el superadministrador o por la empresa: la persona debe cambiarla al entrar.

    `generated`: la generó el sistema (corta, tipo «Ruta4827»): no pasa por las reglas de contraseñas propias.
    """
    if user.is_staff:
        raise ValidationError("Las cuentas internas no usan este flujo.")
    user.must_change_password = False
    change(user, password, request=request, actor=actor, validate=not generated)
    user.must_change_password = True
    user.save(update_fields=["must_change_password"])
    audit.record(
        category=Category.PERMISSION,
        action="Contraseña temporal asignada",
        request=request,
        actor=actor,
        tenant_id=tenant_id,
        scope=scope,
        obj=user,
    )


@transaction.atomic
def remove_mfa(user: User, *, actor, request=None, tenant_id=None, reason: str = "") -> None:
    """Quita la verificación en dos pasos de una cuenta de empresa. Nunca del personal de NautilusTech."""
    from django_otp.plugins.otp_totp.models import TOTPDevice

    if user.is_staff:
        raise ValidationError("El personal de NautilusTech siempre usa verificación en dos pasos.")
    TOTPDevice.objects.filter(user=user).delete()
    audit.record(
        category=Category.PERMISSION,
        action="Verificación en dos pasos desactivada",
        request=request,
        actor=actor,
        tenant_id=tenant_id,
        scope=Scope.PLATFORM,
        obj=user,
        reason=reason,
    )


@transaction.atomic
def change(user: User, new_password: str, *, request=None, actor=None, validate: bool = True) -> None:
    """Guarda la nueva y cierra las demás sesiones: web (por el hash de sesión) y celulares (tokens)."""
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    if validate:
        validate_password(new_password, user=user)
    if user.must_change_password and user.check_password(new_password):
        raise ValidationError("Elige una contraseña distinta de la temporal.")
    user.set_password(new_password)
    user.must_change_password = False
    user.save(update_fields=["password", "must_change_password"])
    for tok in OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True):
        BlacklistedToken.objects.get_or_create(token=tok)
    audit.record(category=Category.AUTH, action="Contraseña cambiada", request=request, actor=actor or user, scope=Scope.PLATFORM, obj=user)
