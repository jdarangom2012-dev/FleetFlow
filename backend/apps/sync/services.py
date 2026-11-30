"""Motor de sincronización del servidor (docs/02-arquitectura.md, ADR-006 y ADR-016).

- Push: idempotente por (empresa, event_id), resultado individual, ACK solo tras commit.
- Pull: incremental por ChangeLog con cursor opaco firmado; respeta permisos.
- Bootstrap: snapshot paginado con cursor consistente.
- Suspensión: los eventos se guardan como `held` y se aplican al reactivar.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from django.core import signing
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.core.errors import BusinessError
from apps.licensing import services as licensing
from apps.licensing.models import OPERATIVE_STATUSES, SubscriptionStatus

from . import registry
from .models import ChangeLog, Device, SyncEvent, SyncResult

CURSOR_SALT = "fleetflow.sync.cursor"
MAX_PUSH_EVENTS = 100
MAX_PULL = 500
OPERATIONS = {"create", "update", "delete"}


@dataclass
class SyncContext:
    tenant_id: str
    user: object
    roles: set[str]
    device: Device | None = None


# ------------------------------------------------------------------ cursores


def make_cursor(tenant_id, seq: int) -> str:
    return signing.dumps({"t": str(tenant_id), "s": int(seq)}, salt=CURSOR_SALT, compress=True)


def read_cursor(tenant_id, cursor: str | None) -> int:
    if not cursor:
        return 0
    data = signing.loads(cursor, salt=CURSOR_SALT)  # BadSignature si fue alterado
    if data.get("t") != str(tenant_id):
        raise signing.BadSignature("Cursor de otra empresa")
    return int(data["s"])


def current_seq(tenant_id) -> int:
    last = ChangeLog.objects.filter(tenant_id=tenant_id).order_by("-seq").values_list("seq", flat=True).first()
    return last or 0


# ---------------------------------------------------------------------- push


def payload_hash(event: dict) -> str:
    canonical = {k: event.get(k) for k in ("entity", "entity_id", "operation", "base_version", "schema_version", "occurred_at", "payload")}
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def _result(event_id, status, **extra) -> dict:
    return {"event_id": str(event_id), "status": status, **extra}


def _record_change(ctx: SyncContext, handler, obj, op: str):
    custom = getattr(handler, "record_change", None)
    if custom is not None:
        custom(ctx, obj, op)  # p. ej. una transición registra el cambio del servicio, no del evento
        return
    ChangeLog.objects.create(
        tenant_id=ctx.tenant_id,
        entity=handler.entity,
        entity_id=obj.pk,
        version=obj.version,
        op="delete" if op == "delete" or handler.is_deleted(obj) else "upsert",
        owner_user_id=handler.owner_user_id(obj),
    )


def apply_event(ctx: SyncContext, ev: dict, received_at=None) -> dict:
    """Aplica un evento ya validado en forma. Devuelve el cuerpo de resultado (acked/held/conflict/rejected)."""
    handler = registry.get(ev["entity"])
    if handler is None:
        code = "not_syncable_offline" if ev["entity"] in registry.NOT_SYNCABLE_OFFLINE else "unknown_entity"
        msg = "Los vehículos se registran en línea desde el panel." if code == "not_syncable_offline" else "Entidad desconocida."
        return _result(ev["event_id"], SyncResult.REJECTED, code=code, message=msg)
    if ev["operation"] not in handler.operations:
        return _result(ev["event_id"], SyncResult.REJECTED, code="invalid_operation", message="Operación no permitida.")
    if not licensing.has_module(ctx.tenant_id, handler.module):
        decision = licensing.withdrawn_module_decision(
            ctx.tenant_id, handler.module, parse_datetime(str(ev.get("occurred_at") or "")), received_at or timezone.now()
        )
        if decision == "hold":
            return _result(
                ev["event_id"],
                SyncResult.HELD,
                code="module_not_in_plan",
                message="Recibido y guardado para revisión: esta función ya no está en el plan de tu empresa.",
            )
        if decision == "reject":
            return _result(
                ev["event_id"], SyncResult.REJECTED, code="module_not_in_plan", message="Esta función no está incluida en tu plan."
            )
    try:
        with transaction.atomic():
            obj = handler.apply(
                operation=ev["operation"],
                entity_id=ev["entity_id"],
                payload=ev.get("payload") or {},
                base_version=ev.get("base_version"),
                ctx=ctx,
            )
            _record_change(ctx, handler, obj, ev["operation"])
        return _result(ev["event_id"], SyncResult.ACKED, entity_version=obj.version, record=handler.serialize(obj))
    except registry.SyncConflict as c:
        return _result(
            ev["event_id"],
            SyncResult.CONFLICT,
            code="version_conflict",
            message=c.message,
            server_version=c.server_version,
            server_record=c.server_record,
        )
    except registry.SyncRejected as r:
        return _result(ev["event_id"], SyncResult.REJECTED, code=r.code, message=r.message, errors=r.errors)


def _shape_error(ev) -> str | None:
    for key in ("event_id", "entity", "entity_id", "operation", "occurred_at"):
        if not ev.get(key):
            return f"Falta {key}"
    if ev["operation"] not in OPERATIONS:
        return "Operación no válida"
    if parse_datetime(str(ev["occurred_at"])) is None:
        return "occurred_at no es ISO 8601"
    if not isinstance(ev.get("payload", {}), dict):
        return "payload debe ser un objeto"
    return None


def push(ctx: SyncContext, events: list[dict]) -> list[dict]:
    """Procesa un lote. Cada evento en su propio savepoint: un error no bloquea los demás."""
    sub_status = licensing.entitlements(ctx.tenant_id)
    operative = bool(sub_status and sub_status.subscription_status in OPERATIVE_STATUSES)
    results = []
    for ev in events:
        problem = _shape_error(ev)
        if problem:
            results.append(_result(ev.get("event_id", ""), SyncResult.REJECTED, code="malformed_event", message=problem))
            continue
        h = payload_hash(ev)
        existing = SyncEvent.objects.filter(tenant_id=ctx.tenant_id, event_id=ev["event_id"]).first()
        if existing is not None:
            if existing.payload_hash != h:
                results.append(
                    _result(ev["event_id"], SyncResult.REJECTED, code="payload_mismatch", message="El mismo ID llegó con otro contenido.")
                )
            else:
                results.append(existing.result_body)  # reintento: mismo resultado, sin duplicar
            continue
        if operative:
            body = apply_event(ctx, ev)
        else:
            expired = bool(sub_status and sub_status.subscription_status == SubscriptionStatus.EXPIRED)
            body = _result(
                ev["event_id"],
                SyncResult.HELD,
                code="subscription_expired" if expired else "subscription_suspended",
                message="Recibido y guardado; se aplicará al reactivar la suscripción.",
            )
        with transaction.atomic():
            SyncEvent.objects.create(
                tenant_id=ctx.tenant_id,
                event_id=ev["event_id"],
                device=ctx.device,
                actor=ctx.user,
                entity=ev["entity"],
                entity_id=ev["entity_id"],
                operation=ev["operation"],
                base_version=ev.get("base_version"),
                schema_version=ev.get("schema_version") or 1,
                occurred_at=parse_datetime(str(ev["occurred_at"])),
                payload=ev.get("payload") or {},
                payload_hash=h,
                result=body["status"],
                result_body=body,
                applied_at=timezone.now() if body["status"] == SyncResult.ACKED else None,
            )
        results.append(body)
    if ctx.device is not None:
        Device.objects.filter(pk=ctx.device.pk).update(last_sync_at=timezone.now(), last_seen_at=timezone.now())
    return results


def event_results(ctx: SyncContext, event_ids: list[str]) -> list[dict]:
    """Estado actual de eventos ya enviados (p. ej. retenidos que luego se aplicaron)."""
    rows = SyncEvent.objects.filter(tenant_id=ctx.tenant_id, actor=ctx.user, event_id__in=event_ids[:MAX_PULL])
    return [r.result_body for r in rows]


def apply_held_events(tenant_id) -> dict:
    """Aplica en orden los eventos retenidos de una empresa reactivada (ADR-016)."""
    from apps.accounts.permissions import roles_in

    try:
        licensing.assert_operative(tenant_id)
    except BusinessError:
        return {"applied": 0, "needs_review": 0, "still_held": 0}  # volvió a vencerse antes de correr la tarea
    applied = failed = still_held = 0
    for ev in (
        SyncEvent.objects.filter(tenant_id=tenant_id, result=SyncResult.HELD)
        .select_related("actor", "device")
        .order_by("received_at", "id")
    ):
        ctx = SyncContext(tenant_id=str(tenant_id), user=ev.actor, roles=roles_in(ev.actor, tenant_id), device=ev.device)
        body = apply_event(
            ctx,
            {
                "event_id": str(ev.event_id),
                "entity": ev.entity,
                "entity_id": str(ev.entity_id),
                "operation": ev.operation,
                "base_version": ev.base_version,
                "payload": ev.payload,
                "occurred_at": ev.occurred_at.isoformat(),
            },
            received_at=ev.received_at,
        )
        if body["status"] == SyncResult.HELD:
            still_held += 1
            if body != ev.result_body:
                ev.result_body = body
                ev.save(update_fields=["result_body"])
            continue
        body["was_held"] = True
        ev.result = body["status"]
        ev.result_body = body
        ev.applied_at = timezone.now() if body["status"] == SyncResult.ACKED else None
        ev.save(update_fields=["result", "result_body", "applied_at"])
        applied += body["status"] == SyncResult.ACKED
        failed += body["status"] != SyncResult.ACKED
    return {"applied": applied, "needs_review": failed, "still_held": still_held}


# ---------------------------------------------------------------------- pull


def entitlements_payload(tenant_id) -> dict | None:
    from apps.tenancy.models import TenantSettings

    ent = licensing.entitlements(tenant_id)
    if ent is None:
        return None
    cfg = TenantSettings.objects.filter(tenant_id=tenant_id).first()
    extra = {}
    if cfg:
        extra["gps"] = {"moving_seconds": cfg.gps_moving_seconds, "stopped_seconds": cfg.gps_stopped_seconds}
        extra["doc_alert_days"] = cfg.doc_alert_days
        if cfg.emergency_phone:
            extra["emergency"] = {"name": cfg.emergency_name or "Contacto de emergencia", "phone": cfg.emergency_phone}
    return {**ent.as_dict(), **extra}


def pull(ctx: SyncContext, cursor: str | None, limit: int = MAX_PULL) -> dict:
    since = read_cursor(ctx.tenant_id, cursor)
    limit = max(1, min(limit, MAX_PULL))
    rows = list(ChangeLog.objects.filter(tenant_id=ctx.tenant_id, seq__gt=since).order_by("seq")[: limit + 1])
    has_more = len(rows) > limit
    rows = rows[:limit]
    latest: dict[tuple[str, str], ChangeLog] = {}
    for r in rows:
        latest[(r.entity, str(r.entity_id))] = r
    changes = []
    by_entity: dict[str, list[str]] = {}
    for entity, eid in latest:
        by_entity.setdefault(entity, []).append(eid)
    for entity, ids in by_entity.items():
        handler = registry.get(entity)
        if handler is None:
            continue
        visible = {str(o.pk): o for o in handler.visible_queryset(ctx).filter(pk__in=ids)}
        for eid in ids:
            log = latest[(entity, eid)]
            obj = visible.get(eid)
            if obj is None:
                # Si el usuario no puede verlo, solo se informa el borrado de algo que pudo tener antes.
                if log.op == "delete" or log.owner_user_id == ctx.user.pk:
                    changes.append({"seq": log.seq, "entity": entity, "id": eid, "version": log.version, "op": "delete"})
                continue
            if handler.is_deleted(obj):
                changes.append({"seq": log.seq, "entity": entity, "id": eid, "version": obj.version, "op": "delete"})
            else:
                changes.append(
                    {"seq": log.seq, "entity": entity, "id": eid, "version": obj.version, "op": "upsert", "data": handler.serialize(obj)}
                )
    changes.sort(key=lambda c: c["seq"])
    new_seq = rows[-1].seq if rows else since
    return {
        "changes": changes,
        "cursor": make_cursor(ctx.tenant_id, new_seq),
        "has_more": has_more,
        "entitlements": entitlements_payload(ctx.tenant_id),
    }


def bootstrap(ctx: SyncContext, page_token: str | None, page_size: int = 200) -> dict:
    """Snapshot paginado. El cursor final se fija en la primera página para que sea consistente."""
    if page_token:
        state = signing.loads(page_token, salt=CURSOR_SALT + ".bootstrap")
        if state.get("t") != str(ctx.tenant_id):
            raise signing.BadSignature("Token de otra empresa")
    else:
        state = {"t": str(ctx.tenant_id), "seq": current_seq(ctx.tenant_id), "entity_index": 0, "after": None}
    handlers = sorted(registry.all_handlers().values(), key=lambda h: h.entity)
    records = []
    entity_index, after = state["entity_index"], state["after"]
    while entity_index < len(handlers):
        handler = handlers[entity_index]
        # Sin filtro por módulo: al bajar de plan, lo ya registrado se conserva en lectura (doc 06 §6).
        qs = handler.visible_queryset(ctx).order_by("pk")
        if after:
            qs = qs.filter(pk__gt=after)
        wanted = page_size - len(records)
        batch = list(qs[:wanted])
        records.extend(
            {"entity": handler.entity, "id": str(o.pk), "version": o.version, "data": handler.serialize(o)}
            for o in batch
            if not handler.is_deleted(o)
        )
        if len(batch) < wanted:
            entity_index, after = entity_index + 1, None  # entidad agotada
        else:
            after = str(batch[-1].pk)
            break
    done = entity_index >= len(handlers)
    next_token = None if done else signing.dumps({**state, "entity_index": entity_index, "after": after}, salt=CURSOR_SALT + ".bootstrap")
    return {
        "records": records,
        "next": next_token,
        "cursor": make_cursor(ctx.tenant_id, state["seq"]) if done else None,
        "entitlements": entitlements_payload(ctx.tenant_id),
    }
