"""El cupo de vehículos reconoce PENDIENTE_PAGO (opera) y la prueba terminada (no opera). ADR-024."""
from django.db import migrations

SQL = r"""
CREATE OR REPLACE FUNCTION ff_enforce_vehicle_license() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  prev text := current_setting('app.scope', true);
  sub record;
  used bigint;
  today date;
BEGIN
  -- Solo cuando el vehículo pasa a ocupar licencia (alta o reactivación).
  IF NEW.deleted_at IS NOT NULL OR NEW.status NOT IN ('ACTIVO', 'TALLER') THEN
    RETURN NEW;
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.deleted_at IS NULL AND OLD.status IN ('ACTIVO', 'TALLER') THEN
    RETURN NEW;
  END IF;
  PERFORM set_config('app.scope', 'system', true);
  SELECT id, status, max_vehicles, starts_at, ends_at, trial_ends_at INTO sub
    FROM licensing_subscription
   WHERE tenant_id = NEW.tenant_id AND status <> 'CANCELADA'
   FOR UPDATE;
  SELECT count(*) INTO used FROM fleet_vehicle
   WHERE tenant_id = NEW.tenant_id AND deleted_at IS NULL AND status IN ('ACTIVO', 'TALLER') AND id <> NEW.id;
  PERFORM set_config('app.scope', COALESCE(prev, ''), true);
  -- Fecha de Colombia, igual que la aplicación (no la del servidor).
  today := (now() AT TIME ZONE 'America/Bogota')::date;
  IF sub.id IS NULL OR sub.status NOT IN ('PRUEBA', 'ACTIVA', 'PENDIENTE_PAGO')
     OR sub.starts_at > today OR (sub.ends_at IS NOT NULL AND sub.ends_at < today)
     OR (sub.status = 'PRUEBA' AND sub.trial_ends_at IS NOT NULL AND sub.trial_ends_at < today) THEN
    RAISE EXCEPTION 'subscription_suspended' USING ERRCODE = 'check_violation', HINT = 'La suscripción no está activa.';
  END IF;
  IF used + 1 > sub.max_vehicles THEN
    RAISE EXCEPTION 'license_limit_reached' USING ERRCODE = 'check_violation',
      DETAIL = format('used=%s max=%s', used, sub.max_vehicles);
  END IF;
  RETURN NEW;
END $$;
"""


class Migration(migrations.Migration):
    dependencies = [("fleet", "0002_security"), ("licensing", "0005_seguridad_comercial")]
    operations = [migrations.RunSQL(SQL, migrations.RunSQL.noop)]
