"""Bloqueo temporal tras intentos fallidos de inicio de sesión (consola, panel y API)."""

import hashlib

from django.conf import settings
from django.core.cache import cache


def _key(scope: str, identifier: str, ip: str) -> str:
    raw = f"{scope}:{identifier.strip().lower()}:{ip}".encode()
    return "ff-login:" + hashlib.sha256(raw).hexdigest()


def client_ip(request) -> str:
    return request.META.get("REMOTE_ADDR", "")


def is_locked(scope: str, identifier: str, ip: str) -> bool:
    return cache.get(_key(scope, identifier, ip), 0) >= settings.LOGIN_MAX_ATTEMPTS


def register_failure(scope: str, identifier: str, ip: str) -> int:
    key = _key(scope, identifier, ip)
    try:
        attempts = cache.incr(key)
    except ValueError:
        cache.set(key, 1, settings.LOGIN_LOCKOUT_SECONDS)
        attempts = 1
    return attempts


def reset(scope: str, identifier: str, ip: str) -> None:
    cache.delete(_key(scope, identifier, ip))


def ip_hash(ip: str) -> str:
    return hashlib.sha256(f"{settings.SECRET_KEY}:{ip}".encode()).hexdigest()[:32] if ip else ""
