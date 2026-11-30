"""RLS forzada y llaves foráneas compuestas por empresa (ADR-004)."""

from django.db import migrations

from apps.core.rls import composite_fk, disable_rls, enable_rls, tenant_policy, tenant_unique

TABLES = ["documents_document"]
FKS = [
    ("documents_document", "vehicle_id", "fleet_vehicle"),
    ("documents_document", "driver_id", "fleet_driver"),
    ("documents_document", "replaces_id", "documents_document"),
]

parts = [tenant_unique("documents_document")]
for t in TABLES:
    parts.append(enable_rls(t, tenant_policy()))
for table, col, ref in FKS:
    parts.append(composite_fk(table, f"{table}_{col}_tfk", f"tenant_id, {col}", ref, "tenant_id, id"))


class Migration(migrations.Migration):
    dependencies = [("documents", "0001_initial"), ("expenses", "0002_security")]
    operations = [migrations.RunSQL("\n".join(parts), "".join(disable_rls(t) for t in TABLES))]
