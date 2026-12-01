"""RLS forzada y llave foránea compuesta por empresa (ADR-004)."""

from django.db import migrations

from apps.core.rls import composite_fk, disable_rls, enable_rls, tenant_policy

T = "ai_aijob"


class Migration(migrations.Migration):
    dependencies = [("ai", "0001_initial"), ("expenses", "0002_security")]
    operations = [
        migrations.RunSQL(
            enable_rls(T, tenant_policy()) + composite_fk(T, "ai_aijob_expense_id_tfk", "tenant_id, expense_id", "expenses_expense", "tenant_id, id"),
            disable_rls(T),
        )
    ]
