"""RLS forzada, FK compuestas y reglas de dinero en la BD para gastos, anticipos y liquidaciones.

Trigger `ff_expense_immutable_when_approved`: un gasto APROBADO no cambia de valor, categoría, vehículo,
conductor ni fecha; solo puede pasar a ANULADO (reverso). Capa de defensa además de la del servicio.
"""

from django.db import migrations

from apps.core.rls import CURRENT_SCOPE, CURRENT_TENANT, composite_fk, tenant_unique

T = f"tenant_id = {CURRENT_TENANT} OR {CURRENT_SCOPE} = 'system'"
TABLES = [
    "expenses_expensecategory",
    "expenses_vendor",
    "expenses_expense",
    "expenses_fueldetail",
    "expenses_attachment",
    "expenses_advance",
    "expenses_settlement",
    "expenses_settlementline",
]
REFERENCED = ["expenses_expensecategory", "expenses_expense", "expenses_advance", "expenses_settlement"]
FKS = [
    ("expenses_expense", "driver_id", "fleet_driver"),
    ("expenses_expense", "vehicle_id", "fleet_vehicle"),
    ("expenses_expense", "service_id", "dispatch_service"),
    ("expenses_expense", "category_id", "expenses_expensecategory"),
    ("expenses_fueldetail", "expense_id", "expenses_expense"),
    ("expenses_attachment", "expense_id", "expenses_expense"),
    ("expenses_advance", "driver_id", "fleet_driver"),
    ("expenses_settlement", "driver_id", "fleet_driver"),
    ("expenses_settlementline", "settlement_id", "expenses_settlement"),
    ("expenses_settlementline", "expense_id", "expenses_expense"),
    ("expenses_settlementline", "advance_id", "expenses_advance"),
]

parts = []
for t in TABLES:
    parts.append(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY; ALTER TABLE {t} FORCE ROW LEVEL SECURITY;")
    parts.append(f"DROP POLICY IF EXISTS ff_all ON {t}; CREATE POLICY ff_all ON {t} FOR ALL USING ({T}) WITH CHECK ({T});")
for t in REFERENCED:
    parts.append(tenant_unique(t))
for table, col, ref in FKS:
    parts.append(composite_fk(table, f"{table}_{col}_tenant_fk", f"tenant_id, {col}", ref, "tenant_id, id"))
parts.append(
    """
CREATE OR REPLACE FUNCTION ff_expense_immutable_when_approved() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status = 'APROBADO' THEN
    IF NEW.status NOT IN ('APROBADO', 'ANULADO')
       OR NEW.amount_cop <> OLD.amount_cop OR NEW.category_id <> OLD.category_id
       OR NEW.vehicle_id <> OLD.vehicle_id OR NEW.driver_id <> OLD.driver_id OR NEW.occurred_at <> OLD.occurred_at THEN
      RAISE EXCEPTION 'expense_approved_immutable' USING ERRCODE = 'check_violation',
        HINT = 'Un gasto aprobado no se edita: se reversa (anula) y se reemplaza.';
    END IF;
  END IF;
  IF OLD.status IN ('RECHAZADO', 'ANULADO') AND NEW.status <> OLD.status THEN
    RAISE EXCEPTION 'expense_final_state' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS ff_expense_immutable ON expenses_expense;
CREATE TRIGGER ff_expense_immutable BEFORE UPDATE ON expenses_expense
  FOR EACH ROW EXECUTE FUNCTION ff_expense_immutable_when_approved();
"""
)


class Migration(migrations.Migration):
    dependencies = [("expenses", "0001_initial"), ("fleet", "0002_security")]
    operations = [migrations.RunSQL("\n".join(parts), reverse_sql=migrations.RunSQL.noop)]
