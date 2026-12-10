"""Ingreso con usuario o correo. El nombre de usuario no admite «@», así que nunca se confunde con un correo."""

from __future__ import annotations

from django.contrib.auth.backends import ModelBackend

from .models import User


def find(identifier: str) -> User | None:
    ident = (identifier or "").strip().lower()
    if not ident:
        return None
    field = "email" if "@" in ident else "username"
    return User.objects.filter(**{field: ident}).first()


def canonical(identifier: str) -> str:
    """Mismo contador de intentos fallidos para el usuario y el correo de una cuenta."""
    user = find(identifier)
    return (user.email or user.username) if user else (identifier or "").strip().lower()


class UsernameOrEmailBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        user = find(username)
        if user is None:
            User().set_password(password)  # mismo tiempo de respuesta exista o no la cuenta
            return None
        return user if user.check_password(password) and self.user_can_authenticate(user) else None
