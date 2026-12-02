#!/bin/bash
# Restauración de copias de FleetFlow AI. Corre dentro del contenedor "backup".
#
#   bash /scripts/restore.sh verificar [db-<fecha>.dump]
#       Restaura la copia (la más reciente si no se indica) en una base temporal, compara las filas de cada tabla
#       con los conteos tomados al hacer la copia, comprueba la huella de los archivos y borra la base temporal.
#       No toca la base en uso. Hacerlo al menos una vez por semana.
#
#   CONFIRMAR=REEMPLAZAR bash /scripts/restore.sh reemplazar db-<fecha>.dump
#       Recuperación ante desastre: reemplaza la base en uso por la copia. Detener antes web, worker y beat
#       (docker compose stop web worker beat). Los archivos se restauran aparte (ver la guía del piloto).
set -euo pipefail

DIR=/backups
MODE=${1:-}
FILE=${2:-$(cd "$DIR" && ls -1t db-*.dump 2>/dev/null | head -1)}
[ -n "$FILE" ] || { echo "No hay copias en $DIR"; exit 1; }
FILE=$(basename "$FILE")
BASE=${FILE%.dump}

(cd "$DIR" && sha256sum -c "$FILE.sha256" >/dev/null) || { echo "La huella de $FILE no coincide: copia dañada"; exit 1; }

count_tables() {
  psql -X -q -t -A -v ON_ERROR_STOP=1 -d "$1" <<'SQL'
SELECT table_name || '|' || (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name), false, true, '')))[1]::text
FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name;
SQL
}

case "$MODE" in
  verificar)
    TMP=ff_verificacion_$(date +%s)
    trap 'dropdb --if-exists "$TMP" >/dev/null 2>&1 || true' EXIT
    createdb -T template0 "$TMP"
    pg_restore --exit-on-error -d "$TMP" "$DIR/$FILE"
    count_tables "$TMP" > /tmp/restaurada.conteos
    if diff -u "$DIR/$BASE.conteos" /tmp/restaurada.conteos > /tmp/diferencias; then
      tables=$(wc -l < /tmp/restaurada.conteos)
      rows=$(awk -F'|' '{s+=$2} END {print s}' /tmp/restaurada.conteos)
      ARCH=archivos-${BASE#db-}.tar.gz
      if [ -f "$DIR/$ARCH" ]; then
        (cd "$DIR" && sha256sum -c "$ARCH.sha256" >/dev/null) && tar -tzf "$DIR/$ARCH" >/dev/null
        files="archivos íntegros ($(tar -tzf "$DIR/$ARCH" | grep -vc '/$') entradas)"
      else
        files="sin copia de archivos"
      fi
      echo "RESTAURACIÓN VERIFICADA: $FILE, $tables tablas, $rows filas idénticas a la copia; $files"
    else
      echo "LA RESTAURACIÓN NO COINCIDE con los conteos de la copia:"
      cat /tmp/diferencias
      exit 1
    fi
    ;;
  reemplazar)
    [ "${CONFIRMAR:-}" = "REEMPLAZAR" ] || { echo "Para reemplazar la base en uso defina CONFIRMAR=REEMPLAZAR"; exit 1; }
    OLD="${APP_DB_NAME}_antes_$(date +%Y%m%d%H%M)"
    psql -X -q -v ON_ERROR_STOP=1 -d postgres -c "ALTER DATABASE \"$APP_DB_NAME\" RENAME TO \"$OLD\";"
    createdb -T template0 -O "$APP_DB_USER" "$APP_DB_NAME"
    pg_restore --exit-on-error -d "$APP_DB_NAME" "$DIR/$FILE"
    echo "Base restaurada desde $FILE. La anterior quedó como $OLD (borrarla cuando todo esté verificado)."
    ;;
  *)
    echo "Uso: restore.sh verificar [archivo] | CONFIRMAR=REEMPLAZAR restore.sh reemplazar archivo"; exit 2 ;;
esac
