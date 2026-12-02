#!/bin/bash
# Ejecuta backup.sh una vez al día a la hora BACKUP_HOUR (hora de Colombia). Si falla, lo registra y reintenta
# en una hora. Se puede forzar una copia con:  docker compose exec backup bash /scripts/backup.sh
set -u
HOUR=${BACKUP_HOUR:-2}
MARK=/backups/.ultima-copia
while true; do
  today=$(date +%F)
  if [ "$(date +%-H)" -ge "$HOUR" ] && [ "$(cat "$MARK" 2>/dev/null)" != "$today" ]; then
    if bash /scripts/backup.sh; then
      echo "$today" > "$MARK"
    else
      echo "{\"time\":\"$(date -Iseconds)\",\"level\":\"ERROR\",\"logger\":\"backup\",\"message\":\"la copia falló; reintento en una hora\"}"
      sleep 3600
    fi
  fi
  sleep 60
done
