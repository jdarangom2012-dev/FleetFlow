"""Catálogo de módulos y planes aprobado el 2026-11-29 (ADR-015). Precios: propuesta."""
from django.db import migrations

MODULES = [
    ("CORE", "Núcleo", "Servicios, gastos, anticipos, liquidaciones, offline y sincronización."),
    ("INSPECTIONS", "Inspecciones", "Inspección preoperacional con hallazgos críticos."),
    ("DOCUMENTS", "Documentos y alertas", "SOAT, revisión técnico-mecánica y licencias con alertas."),
    ("REPORTS", "Dashboard y reportes", "Dashboard, margen y exportación a Excel."),
    ("GPS", "GPS e historial", "Posición en tiempo real e historial de recorridos."),
    ("GEOFENCES", "Geocercas", "Zonas virtuales con eventos de entrada y salida."),
    ("MAINTENANCE", "Mantenimiento preventivo", "Planes por fecha o kilometraje y órdenes."),
    ("PASSENGER_LINK", "Enlace a pasajero", "Enlace temporal y revocable de seguimiento del servicio."),
    ("VOICE", "Gastos por voz", "Registro de gastos dictados, con confirmación."),
    ("OCR", "Lectura de facturas (OCR)", "Extracción de datos de comprobantes, con confirmación."),
    ("ASSISTANT", "Asistente administrativo", "Consultas de solo lectura con herramientas predefinidas."),
]
ESSENTIAL = ["CORE", "INSPECTIONS", "DOCUMENTS", "REPORTS"]
PROFESSIONAL = ESSENTIAL + ["GPS", "GEOFENCES", "MAINTENANCE", "PASSENGER_LINK"]
SMART = PROFESSIONAL + ["VOICE", "OCR", "ASSISTANT"]
PLANS = [
    ("ESENCIAL", "Esencial", 5000, 0, ESSENTIAL),
    ("PROFESIONAL", "Profesional", 10000, 0, PROFESSIONAL),
    ("INTELIGENTE", "Inteligente", 15000, 100, SMART),
]


def seed(apps, schema_editor):
    Module = apps.get_model("licensing", "Module")
    Plan = apps.get_model("licensing", "Plan")
    PlanModule = apps.get_model("licensing", "PlanModule")
    for code, name, desc in MODULES:
        Module.objects.update_or_create(code=code, defaults={"name": name, "description": desc})
    for code, name, price, quota, modules in PLANS:
        plan, _ = Plan.objects.update_or_create(
            code=code, defaults={"name": name, "price_per_vehicle_cop": price, "min_monthly_cop": 25000, "ai_monthly_quota": quota}
        )
        for m in modules:
            PlanModule.objects.get_or_create(plan=plan, module_id=m)


class Migration(migrations.Migration):
    dependencies = [("licensing", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
