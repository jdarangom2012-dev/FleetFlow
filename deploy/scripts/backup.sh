#!/bin/bash
# Copia de seguridad de FleetFlow AI: base de datos (pg_dump) y archivos privados (SeaweedFS).
# Corre dentro del contenedor "backup" (imagen de PostGIS). Variables: PGHOST, PGUSER, PGPASSWORD, APP_DB_NAME,
# BACKUP_KEEP_DAYS. Deja en /backups:
#   db-<fecha>.dump         copia de la base en formato propio de PostgreSQL
#   db-<fecha>.conteos      filas por tabla, tomadas en el mismo instante que la copia (para verificar la restauración)
#   archivos-<fecha>.tar.gz archivos privados
#   <archivo>.sha256        huellas para detectar copias dañadas
set -euo pipefail

DIR=/backups
STAMP=$(date +%Y%m%d-%H%M)
KEEP=${BACKUP_KEEP_DAYS:-14}
mkdir -p "$DIR"
umask 077  # solo el dueño puede leer las copias

log() { echo "{\"time\":\"$(date -Iseconds)\",\"level\":\"$1\",\"logger\":\"backup\",\"message\":\"$2\"}"; }

# Una transacción abierta exporta su instantánea: la copia y los conteos ven exactamente los mismos datos.
coproc PSQL { psql -X -q -t -A -v ON_ERROR_STOP=1 -d "$APP_DB_NAME"; }
echo "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SELECT pg_export_snapshot();" >&"${PSQL[1]}"
read -r SNAP <&"${PSQL[0]}"

pg_dump -Fc --snapshot="$SNAP" -d "$APP_DB_NAME" -f "$DIR/db-$STAMP.dump.partial"

cat >&"${PSQL[1]}" <<'SQL'
SELECT table_name || '|' || (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name), false, true, '')))[1]::text
FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name;
SELECT '__FIN__';
SQL
: > "$DIR/db-$STAMP.conteos.partial"
while read -r line <&"${PSQL[0]}"; do
  [ "$line" = "__FIN__" ] && break
  echo "$line" >> "$DIR/db-$STAMP.conteos.partial"
done
echo "COMMIT;" >&"${PSQL[1]}"
exec {PSQL[1]}>&-
wait "$PSQL_PID" || true

tar -czf "$DIR/archivos-$STAMP.tar.gz.partial" -C /s3data .

for f in "db-$STAMP.dump" "db-$STAMP.conteos" "archivos-$STAMP.tar.gz"; do
  mv "$DIR/$f.partial" "$DIR/$f"
  (cd "$DIR" && sha256sum "$f" > "$f.sha256")
done

find "$DIR" -maxdepth 1 -type f \( -name 'db-*' -o -name 'archivos-*' \) -mtime +"$KEEP" -delete
log INFO "copia $STAMP lista: $(du -h "$DIR/db-$STAMP.dump" | cut -f1) base, $(du -h "$DIR/archivos-$STAMP.tar.gz" | cut -f1) archivos, $(wc -l < "$DIR/db-$STAMP.conteos") tablas"
