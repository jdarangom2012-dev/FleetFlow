"""RLS forzada y llaves foráneas compuestas por empresa (ADR-004)."""

from django.db import migrations

from apps.core.rls import composite_fk, disable_rls, enable_rls, tenant_policy, tenant_unique

TABLES = ["incidents_incidentupdate", "incidents_incidentphoto"]
FKS = [
    ("incidents_incident", "vehicle_id", "fleet_vehicle"),
    ("incidents_incident", "service_id", "dispatch_service"),
    ("incidents_incidentupdate", "incident_id", "incidents_incident"),
    ("incidents_incidentphoto", "incident_id", "incidents_incident"),
]

parts = [tenant_unique("incidents_incident")]
for t in TABLES:
    parts.append(enable_rls(t, tenant_policy()))
for table, col, ref in FKS:
    parts.append(composite_fk(table, f"{table}_{col}_tfk", f"tenant_id, {col}", ref, "tenant_id, id"))


class Migration(migrations.Migration):
    dependencies = [("incidents", "0002_gestion"), ("sync", "0002_security"), ("expenses", "0002_security")]
    operations = [migrations.RunSQL("\n".join(parts), "".join(disable_rls(t) for t in TABLES))]
