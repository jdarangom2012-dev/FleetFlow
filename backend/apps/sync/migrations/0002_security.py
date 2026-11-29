"""RLS forzada para dispositivos, eventos de sincronización, ChangeLog y novedades (ADR-004)."""

from django.db import migrations

from apps.core.rls import CURRENT_SCOPE, CURRENT_TENANT, composite_fk, tenant_unique

T = f"tenant_id = {CURRENT_TENANT} OR {CURRENT_SCOPE} = 'system'"


def policy(table, name, command, using=None, check=None):
    sql = f"DROP POLICY IF EXISTS {name} ON {table}; CREATE POLICY {name} ON {table} FOR {command}"
    if using:
        sql += f" USING ({using})"
    if check:
        sql += f" WITH CHECK ({check})"
    return sql + ";"


def force(table):
    return f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY; ALTER TABLE {table} FORCE ROW LEVEL SECURITY;"


SQL = "\n".join(
    [
        force("sync_device"),
        policy("sync_device", "ff_all", "ALL", using=T, check=T),
        tenant_unique("sync_device"),
        force("sync_syncevent"),
        policy("sync_syncevent", "ff_all", "ALL", using=T, check=T),
        composite_fk("sync_syncevent", "sync_syncevent_tenant_device_fk", "tenant_id, device_id", "sync_device", "tenant_id, id"),
        force("sync_changelog"),
        policy("sync_changelog", "ff_select", "SELECT", using=T),
        policy("sync_changelog", "ff_insert", "INSERT", check=T),
        force("incidents_incident"),
        policy("incidents_incident", "ff_all", "ALL", using=T, check=T),
        # ChangeLog solo de inserción: el cursor del pull depende de que el historial no cambie.
        """
DROP TRIGGER IF EXISTS ff_append_only ON sync_changelog;
CREATE TRIGGER ff_append_only BEFORE UPDATE OR DELETE ON sync_changelog
  FOR EACH ROW EXECUTE FUNCTION ff_append_only();
""",
    ]
)


class Migration(migrations.Migration):
    dependencies = [
        ("sync", "0001_initial"),
        ("incidents", "0001_initial"),
        ("core", "0001_security"),
    ]
    operations = [migrations.RunSQL(SQL, reverse_sql=migrations.RunSQL.noop)]
