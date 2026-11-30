"""RLS forzada y llaves foráneas compuestas por empresa (ADR-004)."""

from django.db import migrations

from apps.core.rls import composite_fk, disable_rls, enable_rls, tenant_policy, tenant_unique

TABLES = ["maintenance_maintenanceplan", "maintenance_maintenanceorder"]
FKS = [
    ("maintenance_maintenanceplan", "vehicle_id", "fleet_vehicle"),
    ("maintenance_maintenanceorder", "vehicle_id", "fleet_vehicle"),
    ("maintenance_maintenanceorder", "plan_id", "maintenance_maintenanceplan"),
    ("maintenance_maintenanceorder", "incident_id", "incidents_incident"),
]

parts = [tenant_unique("maintenance_maintenanceplan")]
for t in TABLES:
    parts.append(enable_rls(t, tenant_policy()))
for table, col, ref in FKS:
    parts.append(composite_fk(table, f"{table}_{col}_tfk", f"tenant_id, {col}", ref, "tenant_id, id"))


class Migration(migrations.Migration):
    dependencies = [("maintenance", "0001_initial"), ("incidents", "0003_seguridad")]
    operations = [migrations.RunSQL("\n".join(parts), "".join(disable_rls(t) for t in TABLES))]
