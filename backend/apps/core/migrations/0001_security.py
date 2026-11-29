"""Aislamiento multiempresa en la base de datos (ADR-004) y restricciones de seguridad.

- RLS con FORCE en todas las tablas con datos de empresa.
- Suscripciones: la empresa solo puede LEER; escribir exige alcance platform/system.
- Auditoría y cambios de suscripción: solo inserción.
- Personal NautilusTech (staff) y membresías de empresa son excluyentes.
- FK compuesta (tenant_id, membership_id) para que un rol no apunte a otra empresa.
"""
from django.db import migrations

from apps.core.rls import CURRENT_SCOPE, CURRENT_TENANT, CURRENT_USER, append_only, composite_fk, tenant_unique

PRIV = f"{CURRENT_SCOPE} IN ('platform', 'system')"
SYSTEM = f"{CURRENT_SCOPE} = 'system'"


def policy(table, name, command, using=None, check=None):
    sql = f"DROP POLICY IF EXISTS {name} ON {table}; CREATE POLICY {name} ON {table} FOR {command}"
    if using:
        sql += f" USING ({using})"
    if check:
        sql += f" WITH CHECK ({check})"
    return sql + ";"


def force(table):
    return f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY; ALTER TABLE {table} FORCE ROW LEVEL SECURITY;"


MY_TENANTS = f"(SELECT m.tenant_id FROM accounts_membership m WHERE m.user_id = {CURRENT_USER})"

SQL = "\n".join(
    [
        # --- Empresas ---------------------------------------------------------
        force("tenancy_tenant"),
        policy("tenancy_tenant", "ff_select", "SELECT", using=f"id = {CURRENT_TENANT} OR {PRIV} OR id IN {MY_TENANTS}"),
        policy("tenancy_tenant", "ff_write", "ALL", using=PRIV, check=PRIV),
        force("tenancy_tenantsettings"),
        policy("tenancy_tenantsettings", "ff_all", "ALL", using=f"tenant_id = {CURRENT_TENANT} OR {PRIV}", check=f"tenant_id = {CURRENT_TENANT} OR {PRIV}"),
        # --- Membresías y roles ----------------------------------------------
        tenant_unique("accounts_membership"),
        force("accounts_membership"),
        policy("accounts_membership", "ff_select", "SELECT", using=f"tenant_id = {CURRENT_TENANT} OR {SYSTEM} OR user_id = {CURRENT_USER}"),
        policy("accounts_membership", "ff_write", "ALL", using=f"tenant_id = {CURRENT_TENANT} OR {SYSTEM}", check=f"tenant_id = {CURRENT_TENANT} OR {SYSTEM}"),
        force("accounts_membershiprole"),
        policy(
            "accounts_membershiprole",
            "ff_select",
            "SELECT",
            using=f"tenant_id = {CURRENT_TENANT} OR {SYSTEM} OR membership_id IN (SELECT m.id FROM accounts_membership m WHERE m.user_id = {CURRENT_USER})",
        ),
        policy("accounts_membershiprole", "ff_write", "ALL", using=f"tenant_id = {CURRENT_TENANT} OR {SYSTEM}", check=f"tenant_id = {CURRENT_TENANT} OR {SYSTEM}"),
        composite_fk("accounts_membershiprole", "accounts_membershiprole_tenant_membership_fk", "tenant_id, membership_id", "accounts_membership", "tenant_id, id"),
        # --- Invitaciones -------------------------------------------------------
        force("accounts_invitation"),
        policy(
            "accounts_invitation",
            "ff_select",
            "SELECT",
            using=(
                f"tenant_id = {CURRENT_TENANT} OR {SYSTEM} "
                f"OR token_hash = NULLIF(current_setting('app.invitation_token_hash', true), '') "
                f"OR ({CURRENT_SCOPE} = 'platform' AND kind = 'OWNER_INICIAL')"
            ),
        ),
        policy("accounts_invitation", "ff_write", "ALL", using=f"tenant_id = {CURRENT_TENANT} OR {SYSTEM}", check=f"tenant_id = {CURRENT_TENANT} OR {SYSTEM}"),
        # --- Acceso de soporte ------------------------------------------------
        force("accounts_supportaccessgrant"),
        policy("accounts_supportaccessgrant", "ff_select", "SELECT", using=f"tenant_id = {CURRENT_TENANT} OR {PRIV}"),
        policy("accounts_supportaccessgrant", "ff_write", "ALL", using=f"tenant_id = {CURRENT_TENANT} OR {SYSTEM}", check=f"tenant_id = {CURRENT_TENANT} OR {SYSTEM}"),
        # --- Suscripciones: la empresa solo lee -----------------------------------
        force("licensing_subscription"),
        policy("licensing_subscription", "ff_select", "SELECT", using=f"tenant_id = {CURRENT_TENANT} OR {PRIV}"),
        policy("licensing_subscription", "ff_insert", "INSERT", check=PRIV),
        policy("licensing_subscription", "ff_update", "UPDATE", using=PRIV, check=PRIV),
        policy("licensing_subscription", "ff_delete", "DELETE", using="false"),
        force("licensing_subscriptionchange"),
        policy("licensing_subscriptionchange", "ff_select", "SELECT", using=f"tenant_id = {CURRENT_TENANT} OR {PRIV}"),
        policy("licensing_subscriptionchange", "ff_insert", "INSERT", check=PRIV),
        append_only("licensing_subscriptionchange"),
        # --- Auditoría ----------------------------------------------------------
        force("audit_auditevent"),
        policy(
            "audit_auditevent",
            "ff_select",
            "SELECT",
            using=f"tenant_id = {CURRENT_TENANT} OR (scope = 'PLATFORM' AND {PRIV})",
        ),
        policy("audit_auditevent", "ff_insert", "INSERT", check="true"),
        append_only("audit_auditevent"),
        # --- Staff y membresías excluyentes ----------------------------------------
        f"""
CREATE OR REPLACE FUNCTION ff_check_membership_not_staff() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM accounts_user u WHERE u.id = NEW.user_id AND (u.is_staff OR u.is_superuser)) THEN
    RAISE EXCEPTION 'El personal NautilusTech no puede tener membresías de empresa' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS ff_membership_not_staff ON accounts_membership;
CREATE TRIGGER ff_membership_not_staff BEFORE INSERT OR UPDATE OF user_id ON accounts_membership
  FOR EACH ROW EXECUTE FUNCTION ff_check_membership_not_staff();

CREATE OR REPLACE FUNCTION ff_check_staff_without_memberships() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE prev text := current_setting('app.scope', true); found boolean;
BEGIN
  IF NEW.is_staff OR NEW.is_superuser THEN
    PERFORM set_config('app.scope', 'system', true);
    SELECT EXISTS (SELECT 1 FROM accounts_membership m WHERE m.user_id = NEW.id) INTO found;
    PERFORM set_config('app.scope', COALESCE(prev, ''), true);
    IF found THEN
      RAISE EXCEPTION 'Una cuenta con membresías de empresa no puede ser personal NautilusTech' USING ERRCODE = 'check_violation';
    END IF;
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS ff_staff_without_memberships ON accounts_user;
CREATE TRIGGER ff_staff_without_memberships BEFORE INSERT OR UPDATE OF is_staff, is_superuser ON accounts_user
  FOR EACH ROW EXECUTE FUNCTION ff_check_staff_without_memberships();
""",
        # --- Indicadores agregados para la consola (sin filas operativas) -----------
        f"""
CREATE OR REPLACE FUNCTION ff_platform_tenant_usage()
RETURNS TABLE (tenant_id uuid, active_users bigint, vehicles_in_use bigint) LANGUAGE plpgsql AS $$
DECLARE prev text := current_setting('app.scope', true);
BEGIN
  IF COALESCE(prev, '') NOT IN ('platform', 'system') THEN
    RAISE EXCEPTION 'Solo disponible en la consola de plataforma' USING ERRCODE = 'insufficient_privilege';
  END IF;
  PERFORM set_config('app.scope', 'system', true);
  RETURN QUERY
    SELECT t.id,
           (SELECT count(*) FROM accounts_membership m WHERE m.tenant_id = t.id AND m.status = 'ACTIVA'),
           0::bigint  -- vehículos: se conecta con fleet_vehicle en el Sprint 03
    FROM tenancy_tenant t;
  PERFORM set_config('app.scope', prev, true);
END $$;
""",
    ]
)


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("tenancy", "0001_initial"),
        ("accounts", "0001_initial"),
        ("licensing", "0001_initial"),
        ("audit", "0001_initial"),
    ]

    operations = [migrations.RunSQL(SQL, reverse_sql=migrations.RunSQL.noop)]
