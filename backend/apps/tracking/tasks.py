import logging

from celery import shared_task

from apps.core import context

log = logging.getLogger(__name__)


@shared_task(name="tracking.daily")
def daily_task() -> dict:
    """Crea las particiones del mes siguiente y borra el GPS que superó la retención de cada empresa."""
    from apps.tenancy.models import Tenant

    from .services import ensure_partitions, purge

    with context.system_context():
        ensure_partitions()
        ids = list(Tenant.objects.values_list("pk", flat=True))
    deleted = 0
    for tid in ids:
        try:
            with context.system_context(tenant_id=tid):
                deleted += purge(tid)
        except Exception:
            log.exception("Retención GPS: falló la empresa %s", tid)
    return {"deleted": deleted}
