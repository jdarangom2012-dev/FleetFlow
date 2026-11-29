"""SQL de aislamiento para migraciones (ADR-004, capas 1 y 3).

Las políticas leen parámetros de sesión fijados por `apps.core.context`.
`FORCE ROW LEVEL SECURITY` hace que la política aplique también al dueño de la tabla;
el rol de la aplicación no es superusuario ni tiene BYPASSRLS.
"""

CURRENT_TENANT = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
CURRENT_USER = "NULLIF(current_setting('app.user_id', true), '')::uuid"
CURRENT_SCOPE = "COALESCE(current_setting('app.scope', true), '')"


def enable_rls(table: str, using: str, with_check: str | None = None) -> str:
    with_check = with_check or using
    return f"""
ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS ff_isolation ON {table};
CREATE POLICY ff_isolation ON {table} USING ({using}) WITH CHECK ({with_check});
"""


def disable_rls(table: str) -> str:
    return (
        f"DROP POLICY IF EXISTS ff_isolation ON {table}; "
        f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY; ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;"
    )


def tenant_policy(column: str = "tenant_id", extra: str = "") -> str:
    """Visible si pertenece a la empresa activa, o en alcance system (tareas internas)."""
    base = f"({column} = {CURRENT_TENANT} OR {CURRENT_SCOPE} = 'system')"
    return f"({base} {('OR ' + extra) if extra else ''})"


def composite_fk(table: str, name: str, columns: str, ref_table: str, ref_columns: str) -> str:
    return f"ALTER TABLE {table} ADD CONSTRAINT {name} FOREIGN KEY ({columns}) REFERENCES {ref_table} ({ref_columns}) ON DELETE CASCADE;"


def tenant_unique(table: str) -> str:
    return f"ALTER TABLE {table} ADD CONSTRAINT {table}_tenant_id_uniq UNIQUE (tenant_id, id);"


def append_only(table: str) -> str:
    return f"""
CREATE OR REPLACE FUNCTION ff_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'La tabla % es de solo inserción (auditoría)', TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
END $$;
DROP TRIGGER IF EXISTS ff_append_only ON {table};
CREATE TRIGGER ff_append_only BEFORE UPDATE OR DELETE ON {table}
  FOR EACH ROW EXECUTE FUNCTION ff_append_only();
"""
