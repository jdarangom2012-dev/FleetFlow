"""Aislamiento (RLS forzada + FK compuestas) y licencias en la BD para flota, servicios e inspecciones.

El trigger `ff_enforce_vehicle_license` es la segunda capa de ADR-014: aunque se salte la capa de
servicio (consola, shell, script), ningún INSERT/UPDATE deja más vehículos con licencia que `max_vehicles`.
Bloquea la fila de la suscripción (FOR UPDATE) para serializar altas concurrentes de la misma empresa.
"""

from django.db import migrations

from apps.core.rls import CURRENT_SCOPE, CURRENT_TENANT, composite_fk, tenant_unique

T = f"tenant_id = {CURRENT_TENANT} OR {CURRENT_SCOPE} = 'system'"

TABLES = [
    "fleet_costcenter",
    "fleet_vehicle",
    "fleet_driver",
    "fleet_customer",
    "dispatch_service",
    "dispatch_stop",
    "dispatch_assignment",
    "dispatch_trip",
    "dispatch_serviceevent",
    "inspections_inspectiontemplate",
    "inspections_inspection",
    "inspections_inspectionitem",
]

REFERENCED = ["fleet_costcenter", "fleet_vehicle", "fleet_driver", "fleet_customer", "dispatch_service", "dispatch_assignment", "inspections_inspection"]

FKS = [
    ("fleet_vehicle", "cost_center_id", "fleet_costcenter"),
    ("dispatch_service", "customer_id", "fleet_customer"),
    ("dispatch_stop", "service_id", "dispatch_service"),
    ("dispatch_assignment", "service_id", "dispatch_service"),
    ("dispatch_assignment", "driver_id", "fleet_driver"),
    ("dispatch_assignment", "vehicle_id", "fleet_vehicle"),
    ("dispatch_trip", "service_id", "dispatch_service"),
    ("dispatch_trip", "assignment_id", "dispatch_assignment"),
    ("dispatch_serviceevent", "service_id", "dispatch_service"),
    ("inspections_inspection", "vehicle_id", "fleet_vehicle"),
    ("inspections_inspection", "driver_id", "fleet_driver"),
    ("inspections_inspection", "service_id", "dispatch_service"),
    ("inspections_inspectionitem", "inspection_id", "inspections_inspection"),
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
CREATE OR REPLACE FUNCTION ff_enforce_vehicle_license() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  prev text := current_setting('app.scope', true);
  sub record;
  used bigint;
BEGIN
  -- Solo cuando el vehículo pasa a ocupar licencia (alta o reactivación).
  IF NEW.deleted_at IS NOT NULL OR NEW.status NOT IN ('ACTIVO', 'TALLER') THEN
    RETURN NEW;
  END IF;
  IF TG_OP = 'UPDATE' AND OLD.deleted_at IS NULL AND OLD.status IN ('ACTIVO', 'TALLER') THEN
    RETURN NEW;
  END IF;
  PERFORM set_config('app.scope', 'system', true);
  SELECT id, status, max_vehicles, starts_at, ends_at INTO sub
    FROM licensing_subscription
   WHERE tenant_id = NEW.tenant_id AND status <> 'CANCELADA'
   FOR UPDATE;
  SELECT count(*) INTO used FROM fleet_vehicle
   WHERE tenant_id = NEW.tenant_id AND deleted_at IS NULL AND status IN ('ACTIVO', 'TALLER') AND id <> NEW.id;
  PERFORM set_config('app.scope', COALESCE(prev, ''), true);
  IF sub.id IS NULL OR sub.status NOT IN ('PRUEBA', 'ACTIVA')
     OR sub.starts_at > current_date OR (sub.ends_at IS NOT NULL AND sub.ends_at < current_date) THEN
    RAISE EXCEPTION 'subscription_suspended' USING ERRCODE = 'check_violation', HINT = 'La suscripción no está activa.';
  END IF;
  IF used + 1 > sub.max_vehicles THEN
    RAISE EXCEPTION 'license_limit_reached' USING ERRCODE = 'check_violation',
      DETAIL = format('used=%s max=%s', used, sub.max_vehicles);
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS ff_enforce_vehicle_license ON fleet_vehicle;
CREATE TRIGGER ff_enforce_vehicle_license BEFORE INSERT OR UPDATE OF status, deleted_at ON fleet_vehicle
  FOR EACH ROW EXECUTE FUNCTION ff_enforce_vehicle_license();

-- Indicadores de la consola: ahora cuentan los vehículos que ocupan licencia.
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
           (SELECT count(*) FROM fleet_vehicle v WHERE v.tenant_id = t.id AND v.deleted_at IS NULL AND v.status IN ('ACTIVO', 'TALLER'))
    FROM tenancy_tenant t;
  PERFORM set_config('app.scope', prev, true);
END $$;
"""
)


class Migration(migrations.Migration):
    dependencies = [
        ("fleet", "0001_initial"),
        ("dispatch", "0001_initial"),
        ("inspections", "0001_initial"),
        ("core", "0001_security"),
        ("licensing", "0002_seed_catalog"),
    ]
    operations = [migrations.RunSQL("\n".join(parts), reverse_sql=migrations.RunSQL.noop)]
