"""Descuentos por volumen propuestos en el documento 06: marginales por tramo e INACTIVOS."""
from django.db import migrations

TIERS = [(1, 9, 0), (10, 24, 5), (25, 49, 10), (50, 99, 15)]  # 100 o más: negociación (descuento personalizado)


def seed_discounts(apps):
    Rule = apps.get_model("billing", "DiscountRule")
    Tier = apps.get_model("billing", "DiscountTier")
    rule, created = Rule.objects.get_or_create(name="Volumen por tramos (propuesto)", kind="VOLUMEN", defaults={"active": False})
    if created:
        for lo, hi, pct in TIERS:
            Tier.objects.create(rule=rule, min_vehicles=lo, max_vehicles=hi, percent=pct)


def forward(apps, schema_editor):
    seed_discounts(apps)  # se siembra antes de activar la RLS de estas tablas (0003)


class Migration(migrations.Migration):
    dependencies = [("billing", "0001_initial")]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
