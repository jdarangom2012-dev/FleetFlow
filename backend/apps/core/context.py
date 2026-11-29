"""Contexto de seguridad por solicitud: empresa, usuario y alcance.

Se mantiene en dos lugares sincronizados:
1. Variables de contexto de Python (para los managers del ORM).
2. Parámetros de sesión de PostgreSQL (`app.tenant_id`, `app.user_id`, `app.scope`,
   `app.invitation_token_hash`), que usan las políticas RLS (ADR-004).

Alcances:
- ``tenant``: solicitud de un usuario de empresa con empresa activa.
- ``platform``: consola de superadministración (solo tablas de plataforma).
- ``system``: tareas internas (migraciones de datos, verificaciones de licencia).
"""

from __future__ import annotations

import contextvars
from contextlib import contextmanager
from dataclasses import dataclass, replace
from uuid import UUID

from django.db import connection


@dataclass(frozen=True)
class DbContext:
    tenant_id: str = ""
    user_id: str = ""
    scope: str = ""
    invitation_token_hash: str = ""


_current: contextvars.ContextVar[DbContext] = contextvars.ContextVar("fleetflow_db_context", default=DbContext())  # noqa: B039 - DbContext es inmutable (frozen)

_GUCS = {
    "tenant_id": "app.tenant_id",
    "user_id": "app.user_id",
    "scope": "app.scope",
    "invitation_token_hash": "app.invitation_token_hash",
}


class TenantContextMissing(RuntimeError):
    """Se intentó consultar datos empresariales sin empresa activa."""


def current() -> DbContext:
    return _current.get()


def current_tenant_id() -> str:
    return _current.get().tenant_id


def _apply(ctx: DbContext) -> None:
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cur:
        for attr, guc in _GUCS.items():
            cur.execute("SELECT set_config(%s, %s, false)", [guc, getattr(ctx, attr)])


def set_context(**changes) -> contextvars.Token:
    """Cambia el contexto (sin restaurarlo). Usar `reset_context` con el token devuelto."""
    for key in ("tenant_id", "user_id"):
        if changes.get(key):
            changes[key] = str(UUID(str(changes[key])))
    ctx = replace(_current.get(), **{k: (v or "") for k, v in changes.items()})
    token = _current.set(ctx)
    _apply(ctx)
    return token


def reset_context(token: contextvars.Token) -> None:
    _current.reset(token)
    _apply(_current.get())


def clear_context() -> None:
    _current.set(DbContext())
    _apply(DbContext())


@contextmanager
def db_context(**changes):
    token = set_context(**changes)
    try:
        yield _current.get()
    finally:
        reset_context(token)


def tenant_context(tenant_id, user_id=None):
    return db_context(tenant_id=tenant_id, user_id=user_id, scope="tenant")


def platform_context(user_id=None):
    return db_context(tenant_id="", scope="platform", user_id=user_id)


def system_context(tenant_id=None):
    return db_context(tenant_id=tenant_id or "", scope="system")
