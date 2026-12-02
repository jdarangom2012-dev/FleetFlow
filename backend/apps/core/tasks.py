import logging
import time
from pathlib import Path

from celery import shared_task
from django.conf import settings

log = logging.getLogger(__name__)


def latest_backup_age_hours(folder: Path) -> float | None:
    """Horas desde la copia de base de datos más reciente con huella; None si no hay ninguna."""
    dumps = [p for p in folder.glob("db-*.dump") if p.with_name(p.name + ".sha256").exists()]
    if not dumps:
        return None
    newest = max(p.stat().st_mtime for p in dumps)
    return (time.time() - newest) / 3600


@shared_task(name="core.check_backups")
def check_backups() -> dict:
    """Avisa (registro ERROR, que llega por correo a NautilusTech) si la copia de seguridad está atrasada."""
    folder = settings.BACKUP_STATUS_DIR
    if not folder:
        return {"skipped": True}
    age = latest_backup_age_hours(Path(folder))
    if age is None:
        log.error("Copias de seguridad: no hay ninguna copia en el servidor")
    elif age > settings.BACKUP_MAX_AGE_HOURS:
        log.error("Copias de seguridad: la última tiene %.0f horas", age)
    return {"age_hours": None if age is None else round(age, 1)}
