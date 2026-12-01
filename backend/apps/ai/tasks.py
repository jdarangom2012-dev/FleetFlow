import logging

from celery import shared_task

from apps.core import context

log = logging.getLogger(__name__)


@shared_task(name="ai.process_job", soft_time_limit=180, time_limit=240)
def process_job(tenant_id: str, job_id: str) -> str:
    from .services import process

    with context.system_context(tenant_id=tenant_id):
        job = process(job_id)
    return job.status if job else "missing"


def _each_tenant(fn) -> int:
    from apps.tenancy.models import Tenant

    with context.system_context():
        ids = list(Tenant.objects.values_list("pk", flat=True))
    total = 0
    for tid in ids:
        try:
            with context.system_context(tenant_id=tid):
                total += fn(tid)
        except Exception:
            log.exception("IA: falló la empresa %s", tid)
    return total


@shared_task(name="ai.requeue")
def requeue_task() -> int:
    from .services import requeue

    return _each_tenant(requeue)


@shared_task(name="ai.purge")
def purge_task() -> int:
    from .services import purge

    return _each_tenant(purge)
