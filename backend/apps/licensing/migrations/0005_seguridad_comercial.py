"""RLS e inmutabilidad de precios y retiros de módulo (ADR-004, ADR-024)."""
from django.db import migrations

from apps.core.rls import CURRENT_SCOPE, CURRENT_TENANT, append_only, tenant_unique

PRIV = f"{CURRENT_SCOPE} IN ('platform', 'system')"

SQL = "\n".join(
    [
        tenant_unique("licensing_subscription"),
        f"""
ALTER TABLE licensing_modulewithdrawal ENABLE ROW LEVEL SECURITY;
ALTER TABLE licensing_modulewithdrawal FORCE ROW LEVEL SECURITY;
CREATE POLICY ff_select ON licensing_modulewithdrawal FOR SELECT USING (tenant_id = {CURRENT_TENANT} OR {PRIV});
CREATE POLICY ff_insert ON licensing_modulewithdrawal FOR INSERT WITH CHECK ({PRIV});
""",
        append_only("licensing_modulewithdrawal"),
        """
CREATE OR REPLACE FUNCTION ff_planprice_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Una versión de precio no se borra' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF (NEW.plan_id, NEW.price_per_vehicle_cop, NEW.valid_from) IS DISTINCT FROM (OLD.plan_id, OLD.price_per_vehicle_cop, OLD.valid_from)
     OR (OLD.valid_to IS NOT NULL AND NEW.valid_to IS DISTINCT FROM OLD.valid_to) THEN
    RAISE EXCEPTION 'Una versión de precio no se edita: crea otra' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER ff_planprice_immutable BEFORE UPDATE OR DELETE ON licensing_planprice
  FOR EACH ROW EXECUTE FUNCTION ff_planprice_immutable();
""",
    ]
)


class Migration(migrations.Migration):
    dependencies = [("licensing", "0004_catalogo_comercial")]
    operations = [migrations.RunSQL(SQL, migrations.RunSQL.noop)]
