"""Chequeos de despliegue propios (`manage.py check --deploy`)."""

from django.conf import settings
from django.core.checks import Tags, Warning, register


@register(Tags.security, deploy=True)
def fleetflow_deploy_checks(app_configs, **kwargs):
    issues = []
    if "tile.openstreetmap.org" in settings.MAP_TILES_URL:
        issues.append(
            Warning(
                "El mapa usa las teselas públicas de OpenStreetMap, que no admiten uso comercial intensivo.",
                hint="Definir MAP_TILES_URL con un servidor de teselas propio o contratado (ADR-026).",
                id="fleetflow.W001",
            )
        )
    if not getattr(settings, "ADMINS", None):
        issues.append(
            Warning(
                "No hay correos para alertas de errores.",
                hint="Definir FF_ALERT_EMAILS con los correos de NautilusTech.",
                id="fleetflow.W002",
            )
        )
    return issues
