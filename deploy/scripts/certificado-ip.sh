#!/bin/bash
# Certificado HTTPS gratuito de Let's Encrypt para la IP pública del servidor (pruebas sin dominio).
# Los certificados para IP duran unos 6 días: este script los saca la primera vez y los renueva cuando les quedan
# menos de 3 días. Se programa con cron dos veces al día (ver docs/sprint-piloto/05-azure-sin-dominio.md).
#
# Uso, en la carpeta del despliegue (/opt/fleetflow) y con .env.prod ya lleno:
#   sudo bash scripts/certificado-ip.sh            certificado real
#   sudo PRUEBA=1 bash scripts/certificado-ip.sh   certificado de ensayo (no confiable) para probar sin gastar intentos
#
# Dos modos, según .env.prod:
#   NGINX_DE_LA_VM=1  el Nginx instalado en la VM atiende 80/443 (VM compartida, compose.vm-azure.yml): el desafío se
#                     publica en /var/www/acme-fleetflow y el certificado queda en /etc/nginx/ssl/fleetflow-ip/.
#   sin esa variable  el Nginx de FleetFlow (Docker) atiende 80/443 y lee el certificado de ./certs.
#
# Let's Encrypt permite como máximo 5 certificados iguales por semana; por eso no se renueva antes de tiempo.
set -euo pipefail
cd "$(dirname "$0")/.."

CERTBOT_IMAGE=certbot/certbot:v5.6.0   # Certbot 5.4 o superior: certificados para IP con webroot
NOMBRE=fleetflow-ip
LE="$PWD/letsencrypt"

valor() { grep -E "^$1=" .env.prod | tail -1 | cut -d= -f2- | tr -d '[:space:]"'; }
IP=$(valor SERVER_NAME)
if ! [[ $IP =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; then
  echo "SERVER_NAME en .env.prod debe ser la IP pública del servidor (ahora: '$IP')." >&2
  exit 1
fi

if [ "$(valor NGINX_DE_LA_VM)" = "1" ]; then
  DESTINO=/etc/nginx/ssl/fleetflow-ip
  WEBROOT=/var/www/acme-fleetflow
  mkdir -p "$WEBROOT"
  MODO=(--webroot -w /var/www/acme)
  EXTRA=(-v "$WEBROOT:/var/www/acme")
  recargar() { nginx -t -q && systemctl reload nginx; }
else
  DESTINO="$PWD/certs"
  COMPOSE=(docker compose -f compose.prod.yml --env-file .env.prod)
  if [ -n "$("${COMPOSE[@]}" ps -q nginx 2>/dev/null)" ]; then
    # Nginx de FleetFlow ya arriba: desafío en /.well-known/acme-challenge/ (volumen acme).
    MODO=(--webroot -w /var/www/acme)
    EXTRA=(-v fleetflow-prod_acme:/var/www/acme)
  else
    # Primera vez, antes de arrancar Nginx: Certbot atiende el puerto 80 por unos segundos.
    MODO=(--standalone)
    EXTRA=(-p 80:80)
  fi
  recargar() { [ -z "$("${COMPOSE[@]}" ps -q nginx 2>/dev/null)" ] || "${COMPOSE[@]}" exec -T nginx nginx -s reload; }
fi

mkdir -p "$LE" "$DESTINO"
ACTUAL="$LE/live/$NOMBRE/fullchain.pem"
if [ -f "$ACTUAL" ] && [ -z "${PRUEBA:-}" ] && openssl x509 -checkend 259200 -noout -in "$ACTUAL" >/dev/null \
   && openssl x509 -noout -text -in "$ACTUAL" | grep -q "IP Address:$IP" \
   && ! openssl x509 -noout -issuer -in "$ACTUAL" | grep -qi staging; then
  echo "$(date -Iseconds) El certificado de $IP sigue vigente por más de 3 días; no se renueva."
  exit 0
fi

OPCIONES=(certonly --non-interactive --agree-tos --register-unsafely-without-email
          --preferred-profile shortlived --ip-address "$IP" --cert-name "$NOMBRE" --force-renewal)
[ -n "${PRUEBA:-}" ] && OPCIONES+=(--staging)

docker run --rm -v "$LE:/etc/letsencrypt" "${EXTRA[@]}" "$CERTBOT_IMAGE" "${OPCIONES[@]}" "${MODO[@]}"

# Copias reales (no enlaces): Nginx no ve la carpeta letsencrypt/.
install -m 644 "$LE/live/$NOMBRE/fullchain.pem" "$DESTINO/fullchain.pem"
install -m 600 "$LE/live/$NOMBRE/privkey.pem" "$DESTINO/privkey.pem"
recargar
echo "$(date -Iseconds) Certificado de $IP listo; vence el $(openssl x509 -enddate -noout -in "$DESTINO/fullchain.pem" | cut -d= -f2)."
