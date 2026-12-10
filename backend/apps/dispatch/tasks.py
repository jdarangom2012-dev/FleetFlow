import logging

from celery import shared_task

from apps.core import context

log = logging.getLogger(__name__)


@shared_task(name="dispatch.send_reminders")
def send_reminders_task() -> dict:
    """Cada 5 minutos: recordatorios por correo 24 h y 3 h antes de cada servicio agendado."""
    from apps.tenancy.models import Tenant

    from .reminders import send_due

    with context.system_context():
        ids = list(Tenant.objects.values_list("pk", flat=True))
    sent = 0
    for tid in ids:
        try:
            with context.system_context(tenant_id=tid):
                sent += send_due(tid)
        except Exception:
            log.exception("Recordatorios: falló la empresa %s", tid)
    return {"sent": sent}
