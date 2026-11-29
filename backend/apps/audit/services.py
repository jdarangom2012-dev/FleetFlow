"""Registro de auditoría. Redacta claves sensibles antes de guardar."""

from apps.core import ratelimit

from .models import ActorType, AuditEvent, Scope

SENSITIVE_KEYS = {"password", "token", "secret", "otp", "code", "access", "refresh", "token_hash"}


def _redact(value):
    if isinstance(value, dict):
        return {k: ("[REDACTADO]" if any(s in k.lower() for s in SENSITIVE_KEYS) else _redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return value


def record(
    *,
    category,
    action,
    request=None,
    actor=None,
    tenant_id=None,
    scope=None,
    obj=None,
    changes=None,
    reason="",
    actor_label="",
):
    if actor is None and request is not None and getattr(request, "user", None) and request.user.is_authenticated:
        actor = request.user
    if actor is not None:
        actor_type = ActorType.STAFF if actor.is_staff else ActorType.USER
        actor_label = actor_label or actor.email
    else:
        actor_type = ActorType.SYSTEM if request is None else ActorType.ANONYMOUS
    if scope is None:
        scope = Scope.PLATFORM if (actor is not None and actor.is_staff) or tenant_id is None else Scope.TENANT
    ip = ratelimit.client_ip(request) if request is not None else ""
    return AuditEvent.objects.create(
        tenant_id=tenant_id,
        scope=scope,
        actor=actor,
        actor_label=actor_label[:254],
        actor_type=actor_type,
        category=category,
        action=action[:80],
        object_type=obj.__class__.__name__ if obj is not None else "",
        object_id=str(getattr(obj, "pk", "") or "") if obj is not None else "",
        changes=_redact(changes or {}),
        reason=(reason or "")[:300],
        request_id=getattr(request, "request_id", "") if request is not None else "",
        ip_hash=ratelimit.ip_hash(ip),
    )
