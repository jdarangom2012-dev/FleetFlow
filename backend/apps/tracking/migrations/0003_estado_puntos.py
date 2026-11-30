"""Solo estado de Django: las columnas y sus FK por empresa ya las crea 0002 en SQL."""

import django.db.models.deletion
from django.db import migrations, models


def ref(to):
    return models.ForeignKey(on_delete=django.db.models.deletion.DO_NOTHING, related_name="+", to=to)


class Migration(migrations.Migration):
    dependencies = [
        ("tracking", "0002_geografia_y_seguridad"),
        ("dispatch", "0002_initial"),
        ("fleet", "0003_licencia_estados"),
        ("tenancy", "0003_velocidad"),
    ]
    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField("gpspoint", "tenant", ref("tenancy.tenant"), preserve_default=False),
                migrations.AddField("gpspoint", "trip", ref("dispatch.trip"), preserve_default=False),
                migrations.AddField("gpspoint", "vehicle", ref("fleet.vehicle"), preserve_default=False),
            ]
        )
    ]
