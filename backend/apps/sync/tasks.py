from celery import shared_task

from apps.core import context


@shared_task(name="sync.apply_held_events")
def apply_held_events_task(tenant_id: str) -> dict:
    """Aplica los eventos retenidos de una empresa al reactivar su suscripción (ADR-016)."""
    from .services import apply_held_events

    with context.system_context(tenant_id=tenant_id):
        return apply_held_events(tenant_id)
