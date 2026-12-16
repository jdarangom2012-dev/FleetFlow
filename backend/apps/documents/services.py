from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core import files
from apps.core.errors import BusinessError
from apps.fleet.models import Driver, PersonStatus, Vehicle, VehicleStatus
from apps.tenancy.models import Tenant, TenantSettings

from .models import DRIVER_ONLY, VEHICLE_ONLY, Document, DocumentStatus, DocumentType

EXPIRED, SOON, OK = "VENCIDO", "POR_VENCER", "AL_DIA"


def today(tenant_id) -> date:
    tz = Tenant.objects.values_list("timezone", flat=True).get(pk=tenant_id)
    return timezone.localtime(timezone.now(), ZoneInfo(tz)).date()


def alert_days(tenant_id) -> list[int]:
    raw = TenantSettings.objects.values_list("doc_alert_days", flat=True).filter(tenant_id=tenant_id).first()
    days = sorted({int(d) for d in (raw or []) if type(d) is int and 0 < d <= 365}, reverse=True)
    return days or [30, 15, 7]


def state(expires_at: date, day: date, days: list[int]) -> dict:
    """Estado a una fecha. Vence al terminar su día: el día del vencimiento todavía es «por vencer»."""
    left = (expires_at - day).days
    if left < 0:
        return {"code": EXPIRED, "days": left, "text": f"Vencido hace {-left} día{'s' if left != -1 else ''}", "level": 3}
    if left > max(days):
        return {"code": OK, "days": left, "text": "Al día", "level": 0}
    text = "Vence hoy" if left == 0 else f"Vence en {left} día{'s' if left != 1 else ''}"
    return {"code": SOON, "days": left, "text": text, "level": 2 if left <= min(days) else 1}


def alerts(tenant_id, day: date | None = None) -> list[dict]:
    """Vencidos y por vencer de vehículos y conductores en uso, del más urgente al menos."""
    day, days = day or today(tenant_id), alert_days(tenant_id)
    out = []
    qs = Document.objects.filter(status=DocumentStatus.CURRENT).select_related("vehicle", "driver")
    with_license = set()
    for d in qs:
        if d.type == DocumentType.LICENSE:
            with_license.add(d.driver_id)
        s = d.subject
        if s.deleted_at is not None or s.status in (VehicleStatus.INACTIVE, PersonStatus.INACTIVE):
            continue
        st = state(d.expires_at, day, days)
        if st["code"] != OK:
            out.append({"document": d, "label": d.label, "subject": str(s), "expires_at": d.expires_at, **st})
    # Conductores con la fecha en su ficha, sin documento cargado.
    for dr in Driver.objects.filter(deleted_at__isnull=True, status=PersonStatus.ACTIVE, license_expiry__isnull=False).exclude(
        pk__in=with_license
    ):
        st = state(dr.license_expiry, day, days)
        if st["code"] != OK:
            out.append({"document": None, "label": "Licencia de conducción", "subject": str(dr), "expires_at": dr.license_expiry, **st})
    return sorted(out, key=lambda a: a["days"])


def warnings_for(tenant_id, *, vehicle=None, driver=None, on: date | None = None) -> list[str]:
    """Avisos para asignar un servicio. Informan; nunca bloquean ni afirman validez legal."""
    on = on or today(tenant_id)
    out = []
    for subject, field in ((vehicle, "vehicle"), (driver, "driver")):
        if subject is None:
            continue
        docs = list(Document.objects.filter(status=DocumentStatus.CURRENT, **{field: subject}))
        out += [f"{subject}: {d.label} vence el {d.expires_at:%d/%m/%Y}." for d in docs if d.expires_at < on]
        if field == "driver" and subject.license_expiry and subject.license_expiry < on:
            if not any(d.type == DocumentType.LICENSE for d in docs):
                out.append(f"{subject}: la licencia vence el {subject.license_expiry:%d/%m/%Y}.")
    return out


def _audit(action, doc, actor, request=None, **kw):
    audit.record(
        category=Category.DATA, action=action, request=request, actor=actor, tenant_id=doc.tenant_id, scope=Scope.TENANT, obj=doc, **kw
    )


def _notify(doc: Document) -> None:
    """Para que el teléfono lo reciba: el conductor, o quienes tienen servicios pendientes con el vehículo."""
    from apps.dispatch.models import Service
    from apps.dispatch.services import _driver_users, _log
    from apps.sync.models import ChangeLog

    if doc.driver_id:
        if doc.driver.user_id:
            ChangeLog.objects.create(
                tenant_id=doc.tenant_id,
                entity="document",
                entity_id=doc.pk,
                version=doc.version,
                op="upsert" if doc.status == DocumentStatus.CURRENT else "delete",
                owner_user_id=doc.driver.user_id,
            )
        return
    for s in Service.objects.filter(
        assignments__vehicle_id=doc.vehicle_id, assignments__status="VIGENTE", status__in=["ASIGNADO", "EN_CAMINO", "RECOGIDO"]
    ).distinct():
        _log(s, _driver_users(s))


@transaction.atomic
def create(
    *,
    tenant_id,
    actor,
    type: str,
    expires_at: date,
    vehicle: Vehicle | None = None,
    driver: Driver | None = None,
    name: str = "",
    number: str = "",
    notes: str = "",
    data: bytes | None = None,
    request=None,
) -> Document:
    """Registra o renueva. El actual del mismo tipo queda reemplazado y se conserva."""
    if type not in DocumentType.values:
        raise BusinessError(status_code=422, code="invalid_type", title="Elige el tipo de documento.")
    if (vehicle is None) == (driver is None):
        raise BusinessError(status_code=422, code="subject_required", title="Elige un vehículo o un conductor, no ambos.")
    if type in VEHICLE_ONLY and vehicle is None:
        raise BusinessError(status_code=422, code="subject_mismatch", title=f"{DocumentType(type).label} es de un vehículo.")
    if type in DRIVER_ONLY and driver is None:
        raise BusinessError(status_code=422, code="subject_mismatch", title="La licencia es de un conductor.")
    if type == DocumentType.OTHER and not name.strip():
        raise BusinessError(status_code=422, code="name_required", title="Escribe el nombre del documento.")
    # Serializa por dueño: dos renovaciones a la vez no dejan dos actuales.
    subject = vehicle or driver
    subject.__class__.objects.select_for_update().get(pk=subject.pk)
    current = None
    if type != DocumentType.OTHER:
        current = Document.objects.filter(vehicle=vehicle, driver=driver, type=type, status=DocumentStatus.CURRENT).first()
    if current and expires_at <= current.expires_at:
        raise BusinessError(
            status_code=422,
            code="not_later",
            title=f"El actual vence el {current.expires_at:%d/%m/%Y}. Si está mal escrito, anúlalo y registra el correcto.",
        )
    meta, key = {}, ""
    if data is not None:
        digest, mime, ext = files.check(data, max_bytes=settings.MAX_ATTACHMENT_BYTES)
        key = files.save(tenant_id, "documents", data, ext)
        meta = {"object_key": key, "sha256": digest, "mime": mime}
    try:
        with transaction.atomic():
            if current:
                current.status = DocumentStatus.REPLACED
                current.save(update_fields=["status", "updated_at", "version"])
            doc = Document.objects.create(
                tenant_id=tenant_id,
                vehicle=vehicle,
                driver=driver,
                type=type,
                name=name.strip()[:80] if type == DocumentType.OTHER else "",
                number=number.strip()[:40],
                notes=notes.strip()[:300],
                expires_at=expires_at,
                replaces=current,
                created_by=actor,
                **meta,
            )
            if type == DocumentType.LICENSE:
                driver.license_expiry = expires_at
                driver.save(update_fields=["license_expiry", "updated_at", "version"])
    except IntegrityError:
        if key:
            default_storage.delete(key)
        raise
    if current:
        _notify(current)
    _notify(doc)
    _audit(
        "Documento renovado" if current else "Documento registrado",
        doc,
        actor,
        request,
        changes={"tipo": type, "vence": expires_at.isoformat(), "dueño": str(subject)},
    )
    return doc


@transaction.atomic
def void(doc: Document, *, actor, reason: str, request=None) -> Document:
    """Anula un registro equivocado. Si había reemplazado a otro, ese vuelve a ser el actual."""
    doc = Document.objects.select_for_update(of=("self",)).select_related("vehicle", "driver").get(pk=doc.pk)
    if not reason.strip():
        raise BusinessError(status_code=422, code="reason_required", title="El motivo es obligatorio.")
    if doc.status != DocumentStatus.CURRENT:
        raise BusinessError(status_code=409, code="not_current", title="Solo se anula el documento actual.")
    doc.status, doc.void_reason = DocumentStatus.VOIDED, reason.strip()[:300]
    doc.save(update_fields=["status", "void_reason", "updated_at", "version"])
    prev = Document.objects.filter(pk=doc.replaces_id, status=DocumentStatus.REPLACED).first() if doc.replaces_id else None
    if prev:
        prev.status = DocumentStatus.CURRENT
        prev.save(update_fields=["status", "updated_at", "version"])
        _notify(prev)
    if doc.type == DocumentType.LICENSE:
        doc.driver.license_expiry = prev.expires_at if prev else None
        doc.driver.save(update_fields=["license_expiry", "updated_at", "version"])
    _notify(doc)
    _audit("Documento anulado", doc, actor, request, reason=reason)
    return doc


@transaction.atomic
def update(doc: Document, *, actor, name: str, number: str, expires_at, request=None) -> Document:
    """Corrige nombre, número o vencimiento del documento actual (Juan, 16-dic-2026). Para renovarlo se registra uno nuevo."""
    doc = Document.objects.select_for_update(of=("self",)).select_related("vehicle", "driver").get(pk=doc.pk)
    if doc.status != DocumentStatus.CURRENT:
        raise BusinessError(status_code=409, code="not_current", title="Solo se modifica el documento actual.")
    changes = {}
    for field, value in (("name", (name or "")[:80]), ("number", (number or "")[:40]), ("expires_at", expires_at)):
        if getattr(doc, field) != value:
            changes[field] = {"anterior": str(getattr(doc, field)), "nuevo": str(value)}
            setattr(doc, field, value)
    if not changes:
        return doc
    if doc.type == DocumentType.OTHER and not doc.name:
        raise BusinessError(status_code=422, code="name_required", title="Escribe el nombre del documento.")
    doc.save()
    if doc.type == DocumentType.LICENSE and "expires_at" in changes:
        doc.driver.license_expiry = doc.expires_at
        doc.driver.save(update_fields=["license_expiry", "updated_at", "version"])
    _notify(doc)
    _audit("Documento modificado", doc, actor, request, changes=changes)
    return doc
