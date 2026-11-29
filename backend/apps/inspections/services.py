from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import Category, Scope
from apps.core.errors import BusinessError

from .models import DEFAULT_ITEMS, Inspection, InspectionItem, InspectionResult, InspectionTemplate


def template_for(tenant_id) -> InspectionTemplate:
    tpl = InspectionTemplate.objects.filter(tenant_id=tenant_id, active=True).order_by("-version").first()
    return tpl or InspectionTemplate.objects.create(tenant_id=tenant_id)


def has_blocking_inspection(vehicle) -> bool:
    return Inspection.objects.filter(vehicle=vehicle, result=InspectionResult.CRITICAL, resolved_at__isnull=True).exists()


@transaction.atomic
def record_inspection(
    *, tenant_id, vehicle, driver, items: list[dict], performed_at=None, service=None, inspection_id=None, actor=None, request=None
) -> Inspection:
    """Registra la inspección. El resultado lo calcula el servidor con la plantilla (no se confía en el teléfono)."""
    tpl = template_for(tenant_id)
    catalog = {i["code"]: i for i in (tpl.items or DEFAULT_ITEMS)}
    answered = {i["code"]: i for i in items}
    missing = set(catalog) - set(answered)
    if missing:
        raise BusinessError(
            status_code=422, code="inspection_incomplete", title=f"Faltan elementos por revisar: {', '.join(sorted(missing))}."
        )
    critical = any(not answered[c]["ok"] and catalog[c].get("critical_if_fail") for c in catalog)
    any_fail = any(not answered[c]["ok"] for c in catalog)
    result = InspectionResult.CRITICAL if critical else (InspectionResult.FINDINGS if any_fail else InspectionResult.OK)
    kwargs = {"id": inspection_id} if inspection_id else {}
    insp = Inspection.objects.create(
        tenant_id=tenant_id,
        vehicle=vehicle,
        driver=driver,
        service=service,
        template_version=tpl.version,
        performed_at=performed_at or timezone.now(),
        result=result,
        **kwargs,
    )
    for code, spec in catalog.items():
        a = answered[code]
        InspectionItem.objects.create(
            tenant_id=tenant_id,
            inspection=insp,
            code=code,
            label=spec["label"],
            ok=bool(a["ok"]),
            critical=bool(not a["ok"] and spec.get("critical_if_fail")),
            note=str(a.get("note", ""))[:300],
        )
    if result == InspectionResult.CRITICAL:
        audit.record(
            category=Category.DATA,
            action="Inspección con hallazgo crítico",
            request=request,
            actor=actor,
            tenant_id=tenant_id,
            scope=Scope.TENANT,
            obj=insp,
            changes={"vehiculo": vehicle.plate},
        )
    return insp


@transaction.atomic
def resolve(insp: Inspection, *, actor, note: str, request=None) -> Inspection:
    if not note.strip():
        raise BusinessError(status_code=422, code="reason_required", title="Describe cómo se resolvió el hallazgo.")
    if insp.result != InspectionResult.CRITICAL or insp.resolved_at:
        return insp
    insp.resolved_by, insp.resolved_at, insp.resolution_note = actor, timezone.now(), note.strip()[:300]
    insp.save(update_fields=["resolved_by", "resolved_at", "resolution_note", "updated_at", "version"])
    audit.record(
        category=Category.DATA,
        action="Hallazgo crítico resuelto",
        request=request,
        actor=actor,
        tenant_id=insp.tenant_id,
        scope=Scope.TENANT,
        obj=insp,
        reason=note,
    )
    return insp
