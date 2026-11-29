from celery import shared_task

from apps.core import context


@shared_task(name="billing.run_daily")
def run_daily_task() -> dict:
    """Cada día (hora de Colombia): emite periodos y actualiza pruebas, pagos pendientes y vencidas."""
    from .services import run_daily

    with context.system_context():
        return run_daily()
