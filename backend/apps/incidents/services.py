"""Gestión de incidentes (novedades): seguimiento, cierre y fotos (Sprint 08, ADR-027)."""

from __future__ import annotations

from django.conf import settings
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.permissions import can
from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core import files
from apps.core.errors import BusinessError

from .models import Incident, IncidentPhoto, IncidentStatus, IncidentUpdate

MAX_PHOTOS = 5
ALLOWED = {
    IncidentStatus.OPEN: {IncidentStatus.IN_PROGRESS, IncidentStatus.CLOSED},
    IncidentStatus.IN_PROGRESS: {IncidentStatus.CLOSED},
    IncidentStatus.CLOSED: {IncidentStatus.IN_PROGRESS},  # reabrir, con motivo
}


def _changelog(incident: Incident) -> None:
    from apps.sync.models import ChangeLog

    ChangeLog.objects.create(
        tenant_id=incident.tenant_id,
        entity="incident",
        entity_id=incident.pk,
        version=incident.version,
        op="upsert",
        owner_user_id=incident.reported_by_id,
    )


def _audit(action, obj, actor, request=None, **kw):
    audit.record(
        category=Category.DATA, action=action, request=request, actor=actor, tenant_id=obj.tenant_id, scope=Scope.TENANT, obj=obj, **kw
    )


@transaction.atomic
def report(*, tenant_id, actor, request=None, **data) -> Incident:
    incident = Incident.objects.create(tenant_id=tenant_id, reported_by=actor, **data)
    _changelog(incident)
    _audit("Incidente reportado", incident, actor, request, changes={"tipo": incident.type, "gravedad": incident.severity})
    return incident


@transaction.atomic
def manage(incident: Incident, *, actor, note: str, to: str = "", request=None) -> Incident:
    """Agrega una nota y, si se pide, cambia el estado. La nota siempre es obligatoria."""
    incident = Incident.objects.select_for_update(of=("self",)).get(pk=incident.pk)
    if incident.deleted_at is not None:
        raise BusinessError(status_code=409, code="deleted", title="Quien lo reportó eliminó este incidente.")
    note = note.strip()
    if not note:
        raise BusinessError(status_code=422, code="note_required", title="Escribe qué se hizo.")
    before = incident.status
    if to and to != before:
        if to not in ALLOWED.get(before, set()):
            raise BusinessError(status_code=409, code="invalid_transition", title="Ese cambio de estado no es válido.")
        incident.status = to
        incident.closed_at = timezone.now() if to == IncidentStatus.CLOSED else None
        incident.save(update_fields=["status", "closed_at", "updated_at", "version"])
        _changelog(incident)
    IncidentUpdate.objects.create(
        tenant_id=incident.tenant_id, incident=incident, author=actor, from_status=before, to_status=incident.status, note=note[:500]
    )
    _audit("Incidente gestionado", incident, actor, request, changes={"anterior": before, "nuevo": incident.status}, reason=note)
    return incident


def visible_to(incident: Incident | None, user, roles) -> bool:
    return incident is not None and (can(roles, "incident.view_all") or incident.reported_by_id == user.pk)


@transaction.atomic
def add_photo(incident: Incident, *, actor, data: bytes, declared_sha256: str = "", photo_id=None, request=None) -> IncidentPhoto:
    digest, mime, ext = files.check(data, max_bytes=settings.MAX_ATTACHMENT_BYTES, declared_sha256=declared_sha256, images_only=True)
    Incident.objects.select_for_update(of=("self",)).get(pk=incident.pk)
    existing = IncidentPhoto.objects.filter(incident=incident, sha256=digest).first()
    if existing is None and photo_id:
        existing = IncidentPhoto.objects.filter(pk=photo_id, incident=incident).first()
    if existing:
        return existing  # reintento idempotente
    if incident.photos.count() >= MAX_PHOTOS:
        raise BusinessError(status_code=422, code="too_many_photos", title=f"Máximo {MAX_PHOTOS} fotos por incidente.")
    key = files.save(incident.tenant_id, "incidents", data, ext)
    try:
        with transaction.atomic():
            photo = IncidentPhoto.objects.create(
                tenant_id=incident.tenant_id,
                incident=incident,
                object_key=key,
                sha256=digest,
                mime=mime,
                size=len(data),
                uploaded_by=actor,
                **({"id": photo_id} if photo_id else {}),
            )
    except IntegrityError:
        default_storage.delete(key)
        raise BusinessError(status_code=409, code="duplicate_id", title="Esa foto ya existe.") from None
    _audit("Foto de incidente cargada", incident, actor, request, changes={"sha256": digest[:16], "bytes": len(data)})
    return photo
