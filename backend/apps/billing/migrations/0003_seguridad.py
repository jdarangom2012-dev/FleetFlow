"""Aislamiento y copia inmutable de periodos y pagos."""
from django.db import migrations

from apps.core.rls import CURRENT_SCOPE, CURRENT_TENANT, append_only, composite_fk, tenant_unique

PRIV = f"{CURRENT_SCOPE} IN ('platform', 'system')"


def rls(table, *policies):
    out = [f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;", f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;"]
    return "\n".join(out + [f"CREATE POLICY {n} ON {table} {body};" for n, body in policies])


OWN = f"tenant_id = {CURRENT_TENANT} OR {PRIV}"
READ_OWN = [
    ("ff_select", f"FOR SELECT USING ({OWN})"),
    ("ff_insert", f"FOR INSERT WITH CHECK ({PRIV})"),
    ("ff_update", f"FOR UPDATE USING ({PRIV}) WITH CHECK ({PRIV})"),
]  # sin política DELETE: nadie borra
PLATFORM = [("ff_platform", f"FOR ALL USING ({PRIV}) WITH CHECK ({PRIV})")]

SQL = "\n".join(
    [
        rls("billing_billingperiod", *READ_OWN),
        rls("billing_payment", *READ_OWN),
        rls("billing_usagerecord", *READ_OWN[:2]),
        append_only("billing_usagerecord"),
        rls("billing_promotionassignment", *PLATFORM),
        rls("billing_discountrule", *PLATFORM),
        rls("billing_discounttier", *PLATFORM),
        rls("billing_promotion", *PLATFORM),
        tenant_unique("billing_billingperiod"),
        composite_fk("billing_payment", "billing_payment_tenant_period_fk", "tenant_id, period_id", "billing_billingperiod", "tenant_id, id"),
        composite_fk(
            "billing_billingperiod", "billing_period_tenant_sub_fk", "tenant_id, subscription_id", "licensing_subscription", "tenant_id, id"
        ),
        composite_fk(
            "billing_promotionassignment", "billing_promo_tenant_sub_fk", "tenant_id, subscription_id", "licensing_subscription", "tenant_id, id"
        ),
        """
CREATE OR REPLACE FUNCTION ff_billingperiod_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Un periodo de cobro no se borra: se anula' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF (NEW.tenant_id, NEW.subscription_id, NEW.period_start, NEW.period_end, NEW.plan_code, NEW.unit_price_cop, NEW.vehicles_billed,
      NEW.gross_cop, NEW.discount_cop, NEW.net_cop, NEW.due_date, NEW.discount_rule_id, NEW.promotion_id, NEW.benefit_label)
     IS DISTINCT FROM
     (OLD.tenant_id, OLD.subscription_id, OLD.period_start, OLD.period_end, OLD.plan_code, OLD.unit_price_cop, OLD.vehicles_billed,
      OLD.gross_cop, OLD.discount_cop, OLD.net_cop, OLD.due_date, OLD.discount_rule_id, OLD.promotion_id, OLD.benefit_label)
     OR OLD.status = 'ANULADO' THEN
    RAISE EXCEPTION 'Las condiciones de un periodo emitido no se modifican' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER ff_billingperiod_immutable BEFORE UPDATE OR DELETE ON billing_billingperiod
  FOR EACH ROW EXECUTE FUNCTION ff_billingperiod_immutable();

CREATE OR REPLACE FUNCTION ff_payment_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Un pago no se borra: se anula' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF (NEW.tenant_id, NEW.period_id, NEW.amount_cop, NEW.paid_at, NEW.method, NEW.reference)
     IS DISTINCT FROM (OLD.tenant_id, OLD.period_id, OLD.amount_cop, OLD.paid_at, OLD.method, OLD.reference)
     OR OLD.voided_at IS NOT NULL THEN
    RAISE EXCEPTION 'Un pago registrado no se modifica: se anula' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER ff_payment_immutable BEFORE UPDATE OR DELETE ON billing_payment
  FOR EACH ROW EXECUTE FUNCTION ff_payment_immutable();
""",
    ]
)

class Migration(migrations.Migration):
    dependencies = [("billing", "0002_descuentos"), ("licensing", "0005_seguridad_comercial")]
    operations = [migrations.RunSQL(SQL, migrations.RunSQL.noop)]
