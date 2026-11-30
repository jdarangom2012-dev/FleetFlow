"""Tabla de posiciones particionada por mes, geografía PostGIS, RLS forzada y FK por empresa (ADR-004, ADR-026)."""
from django.db import migrations

from apps.core.rls import CURRENT_SCOPE, CURRENT_TENANT

T = f"tenant_id = {CURRENT_TENANT} OR {CURRENT_SCOPE} = 'system'"


def uniq(table):
    return f"""
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{table}_tenant_id_uniq') THEN
    ALTER TABLE {table} ADD CONSTRAINT {table}_tenant_id_uniq UNIQUE (tenant_id, id);
  END IF;
END $$;"""


def rls(table):
    return (
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY; ALTER TABLE {table} FORCE ROW LEVEL SECURITY;"
        f"DROP POLICY IF EXISTS ff_all ON {table}; CREATE POLICY ff_all ON {table} FOR ALL USING ({T}) WITH CHECK ({T});"
    )


def fk(table, col, ref):
    return f"ALTER TABLE {table} ADD CONSTRAINT {table}_{col}_tenant_fk FOREIGN KEY (tenant_id, {col}) REFERENCES {ref} (tenant_id, id);"


POINTS = f"""
CREATE TABLE tracking_gpspoint (
  id uuid NOT NULL,
  tenant_id uuid NOT NULL,
  vehicle_id uuid NOT NULL,
  trip_id uuid NOT NULL,
  device_id uuid NULL,
  latitude numeric(9,6) NOT NULL CHECK (latitude BETWEEN -90 AND 90),
  longitude numeric(9,6) NOT NULL CHECK (longitude BETWEEN -180 AND 180),
  accuracy_m double precision NOT NULL CHECK (accuracy_m >= 0),
  speed_kmh double precision NULL,
  heading double precision NULL,
  low_accuracy boolean NOT NULL DEFAULT false,
  captured_at timestamptz NOT NULL,
  received_at timestamptz NOT NULL,
  location geography(Point, 4326) GENERATED ALWAYS AS
    (ST_SetSRID(ST_MakePoint(longitude::double precision, latitude::double precision), 4326)::geography) STORED,
  PRIMARY KEY (tenant_id, id, captured_at),
  FOREIGN KEY (tenant_id) REFERENCES tenancy_tenant (id),
  FOREIGN KEY (tenant_id, vehicle_id) REFERENCES fleet_vehicle (tenant_id, id),
  FOREIGN KEY (tenant_id, trip_id) REFERENCES dispatch_trip (tenant_id, id)
) PARTITION BY RANGE (captured_at);
CREATE INDEX tracking_gpspoint_vehicle_idx ON tracking_gpspoint (tenant_id, vehicle_id, captured_at);
CREATE INDEX tracking_gpspoint_geo_idx ON tracking_gpspoint USING gist (location);
CREATE TABLE tracking_gpspoint_default PARTITION OF tracking_gpspoint DEFAULT;

-- Mes anterior, actual y dos siguientes. Cada partición lleva su propia RLS: nadie la lee por fuera de la tabla principal.
CREATE OR REPLACE FUNCTION ff_gps_ensure_partitions() RETURNS void LANGUAGE plpgsql AS $$
DECLARE m date; t text; has_rows boolean;
BEGIN
  FOR i IN -1..2 LOOP
    m := (date_trunc('month', now() AT TIME ZONE 'UTC') + make_interval(months => i))::date;
    t := 'tracking_gpspoint_' || to_char(m, 'YYYYMM');
    IF to_regclass(t) IS NOT NULL THEN CONTINUE; END IF;
    SELECT EXISTS (SELECT 1 FROM tracking_gpspoint_default
                    WHERE captured_at >= m::timestamp AT TIME ZONE 'UTC'
                      AND captured_at < (m + interval '1 month')::timestamp AT TIME ZONE 'UTC') INTO has_rows;
    IF has_rows THEN CONTINUE; END IF;
    EXECUTE format('CREATE TABLE %I PARTITION OF tracking_gpspoint FOR VALUES FROM (%L) TO (%L)', t,
                   m::timestamp AT TIME ZONE 'UTC', (m + interval '1 month')::timestamp AT TIME ZONE 'UTC');
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY ff_all ON %I FOR ALL USING ({T}) WITH CHECK ({T})$p$, t);
  END LOOP;
END $$;
"""

FENCES = """
ALTER TABLE tracking_geofence ADD COLUMN area geography NULL;
CREATE OR REPLACE FUNCTION ff_geofence_area() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE g geometry;
BEGIN
  IF NEW.kind = 'CIRCULO' THEN
    NEW.area := ST_Buffer(ST_SetSRID(ST_MakePoint(NEW.longitude::double precision, NEW.latitude::double precision), 4326)::geography,
                          NEW.radius_m, 32);
  ELSE
    SELECT ST_SetSRID(ST_MakePolygon(ST_AddPoint(l, ST_StartPoint(l))), 4326) INTO g FROM (
      SELECT ST_MakeLine(ST_MakePoint((p.v->>0)::double precision, (p.v->>1)::double precision) ORDER BY p.ord) AS l
        FROM jsonb_array_elements(NEW.ring) WITH ORDINALITY AS p(v, ord)) x;
    IF g IS NULL OR NOT ST_IsValid(g) OR ST_Area(g::geography) < 1 THEN
      RAISE EXCEPTION 'geofence_invalid_polygon' USING ERRCODE = 'check_violation', HINT = 'Los lados del polígono no pueden cruzarse.';
    END IF;
    NEW.area := g::geography;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER ff_geofence_area BEFORE INSERT OR UPDATE OF kind, latitude, longitude, radius_m, ring ON tracking_geofence
  FOR EACH ROW EXECUTE FUNCTION ff_geofence_area();
CREATE INDEX tracking_geofence_area_idx ON tracking_geofence USING gist (area);
"""

TABLES = ["latestposition", "geofence", "geofencestate", "geofenceevent", "speedalert"]
FKS = [
    ("latestposition", "vehicle_id", "fleet_vehicle"),
    ("latestposition", "trip_id", "dispatch_trip"),
    ("geofencestate", "vehicle_id", "fleet_vehicle"),
    ("geofencestate", "geofence_id", "tracking_geofence"),
    ("geofenceevent", "vehicle_id", "fleet_vehicle"),
    ("geofenceevent", "geofence_id", "tracking_geofence"),
    ("geofenceevent", "trip_id", "dispatch_trip"),
    ("speedalert", "vehicle_id", "fleet_vehicle"),
    ("speedalert", "driver_id", "fleet_driver"),
    ("speedalert", "trip_id", "dispatch_trip"),
    ("speedalert", "geofence_id", "tracking_geofence"),
]

SQL = "\n".join(
    [
        uniq("dispatch_trip"),
        uniq("tracking_geofence"),
        POINTS,
        rls("tracking_gpspoint"),
        rls("tracking_gpspoint_default"),
        "SELECT ff_gps_ensure_partitions();",
        FENCES,
        *[rls(f"tracking_{t}") for t in TABLES],
        *[fk(f"tracking_{t}", c, r) for t, c, r in FKS],
    ]
)


class Migration(migrations.Migration):
    dependencies = [
        ("tracking", "0001_initial"),
        ("fleet", "0003_licencia_estados"),
        ("dispatch", "0002_initial"),
        ("tenancy", "0003_velocidad"),
    ]
    operations = [migrations.RunSQL(SQL, migrations.RunSQL.noop)]
