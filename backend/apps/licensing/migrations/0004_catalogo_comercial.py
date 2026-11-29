"""Catálogo comercial del documento 06 (ADR-024). Idempotente: sirve para bases nuevas y existentes.

Los precios quedan como datos editables en la consola; aquí solo se siembra la primera versión.
"""
from datetime import date, timedelta

from django.db import migrations

VALID_FROM = date(2026, 11, 29)

MODULES = [
    ("CORE", "Núcleo", "Vehículos, conductores, viajes, ingresos, gastos, combustible, offline y sincronización."),
    ("INSPECTIONS", "Inspecciones", "Inspección preoperacional con hallazgos críticos."),
    ("DOCUMENTS", "Documentos y alertas", "SOAT, revisión técnico-mecánica y licencias con alertas."),
    ("MAINTENANCE", "Mantenimiento preventivo", "Planes por fecha o kilometraje y órdenes."),
    ("REPORTS", "Dashboard y reportes", "Dashboard, rentabilidad por vehículo y viaje, y exportación a Excel."),
    ("SETTLEMENTS", "Anticipos y liquidaciones", "Anticipos a conductores y liquidación por periodo."),
    ("REPORTS_ADVANCED", "Reportes avanzados", "Comparativos, rentabilidad por cliente y ruta, y reportes programados."),
    ("GPS", "GPS e historial", "Posición desde el celular, mapa e historial de recorridos."),
    ("GEOFENCES", "Geocercas y velocidad", "Zonas virtuales y alertas de velocidad."),
    ("PASSENGER_LINK", "Paradas y enlace a pasajero", "Control de paradas por GPS y seguimiento compartido."),
    ("VOICE", "Gastos por voz", "Registro de gastos dictados, con confirmación."),
    ("OCR", "Lectura de facturas (OCR)", "Extracción de datos de comprobantes, con confirmación."),
    ("ASSISTANT", "Asistente administrativo", "Consultas en lenguaje natural, de solo lectura."),
    ("ANOMALIES", "Anomalías y recomendaciones", "Detección de anomalías y recomendaciones de ahorro."),
    ("SMART_REPORTS", "Reportes inteligentes", "Generación inteligente de reportes."),
]
ESSENTIAL = ["CORE", "INSPECTIONS", "DOCUMENTS", "MAINTENANCE", "REPORTS"]
PROFESSIONAL = ESSENTIAL + ["SETTLEMENTS", "REPORTS_ADVANCED", "GPS", "GEOFENCES", "PASSENGER_LINK"]
SMART = PROFESSIONAL + ["VOICE", "OCR", "ASSISTANT", "ANOMALIES", "SMART_REPORTS"]
PLANS = [
    ("ESENCIAL", "Esencial", 1, 15000, ESSENTIAL),
    ("PROFESIONAL", "Profesional", 2, 30000, PROFESSIONAL),
    ("INTELIGENTE", "Inteligente AI", 3, 50000, SMART),
]


def seed_catalog(apps):
    Module = apps.get_model("licensing", "Module")
    Plan = apps.get_model("licensing", "Plan")
    PlanModule = apps.get_model("licensing", "PlanModule")
    PlanPrice = apps.get_model("licensing", "PlanPrice")
    for code, name, desc in MODULES:
        Module.objects.update_or_create(code=code, defaults={"name": name, "description": desc})
    for code, name, order, price, modules in PLANS:
        plan, _ = Plan.objects.update_or_create(code=code, defaults={"name": name, "sort_order": order})
        PlanModule.objects.filter(plan=plan).exclude(module_id__in=modules).delete()
        for m in modules:
            PlanModule.objects.get_or_create(plan=plan, module_id=m)
        if not PlanPrice.objects.filter(plan=plan).exists():
            PlanPrice.objects.create(
                plan=plan, price_per_vehicle_cop=price, valid_from=VALID_FROM, reason="Precio inicial del documento 06"
            )


def backfill(apps):
    """Empresas existentes: precio pactado = lista vigente y fin de prueba. El cobro no arranca solo."""
    Subscription = apps.get_model("licensing", "Subscription")
    PlanPrice = apps.get_model("licensing", "PlanPrice")
    ModuleWithdrawal = apps.get_model("licensing", "ModuleWithdrawal")
    for sub in Subscription.objects.select_related("plan").all():
        changed = []
        if sub.unit_price_cop is None:
            sub.unit_price_cop = (
                PlanPrice.objects.filter(plan_id=sub.plan_id).order_by("-valid_from").values_list("price_per_vehicle_cop", flat=True).first()
            )
            changed.append("unit_price_cop")
        if sub.status == "PRUEBA" and sub.trial_ends_at is None:
            sub.trial_ends_at = sub.ends_at or sub.starts_at + timedelta(days=sub.plan.trial_days)
            changed.append("trial_ends_at")
        if changed:
            sub.save(update_fields=changed)
        # Empresas que pierden anticipos y liquidaciones por el nuevo reparto: queda registrado el retiro.
        if sub.plan.code == "ESENCIAL" and sub.status != "CANCELADA":
            ModuleWithdrawal.objects.get_or_create(tenant_id=sub.tenant_id, module_id="SETTLEMENTS")


def forward(apps, schema_editor):
    schema_editor.execute("SELECT set_config('app.scope', 'system', true)")
    seed_catalog(apps)
    backfill(apps)
    schema_editor.execute("SELECT set_config('app.scope', '', true)")


class Migration(migrations.Migration):
    dependencies = [("licensing", "0003_comercial"), ("core", "0001_security")]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
