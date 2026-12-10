# Prueba de FleetFlow AI en la VM de Azure, sin dominio y sin gastar

Para NautilusTech. Monta la pila del piloto en la VM de Azure `vm-nautilustech` (Ubuntu 24.04, 7,7 GB de RAM), que
ya atiende otras aplicaciones. No se crea ningún recurso nuevo en Azure y no se toca ninguna otra aplicación.
Juan ejecuta cada paso; nada se despliega sin su autorización.

## Cómo queda

| Tema | En esta prueba |
|---|---|
| Dirección | `https://fleetflow.52-165-89-25.nip.io` (nip.io es gratuito y responde la IP que va en el nombre) |
| HTTPS | Nginx y Certbot que ya tiene la VM, igual que las otras aplicaciones. Certificado de 90 días que se renueva solo |
| Aplicación | Docker: aplicación, tareas, Redis, archivos privados (SeaweedFS), un Nginx interno en `127.0.0.1:8600` y copias de seguridad |
| Base de datos | PostgreSQL 16 de la VM, base propia `fleetflow` con PostGIS. Las demás bases no se tocan |
| Correo | `EMAIL_MODE=consola`: los mensajes quedan en el registro del servidor; nadie los recibe |
| Mapa | MapLibre con teselas públicas de OpenStreetMap: sin Google, sin llave, sin facturación |
| App Android | APK de producción con `https://fleetflow.52-165-89-25.nip.io/api/v1`; sin tráfico sin cifrar |

Archivos: `deploy/compose.prod.yml` + `deploy/compose.vm-azure.yml`, `deploy/env.prueba-ip.example`,
`deploy/nginx/vm-fleetflow.conf`, `deploy/nginx/fleetflow-interno.conf.template`,
`deploy/postgres/preparar-base-externa.sql`.

Si nip.io fallara, `fleetflow.52-165-89-25.sslip.io` funciona igual (cambiar el nombre en `.env.prod`, en el sitio
de Nginx y sacar el certificado de nuevo).

## Paso 1. Revisar la VM — hecho el 2-dic-2026

Docker 29.6 y Compose 5.3, PostgreSQL 16.15, Nginx del sistema en 80/443 con Certbot 2.9, 4,6 GB libres en disco.

## Paso 2. Preparar la VM

```bash
ss -ltn | grep -E ':8600 ' || echo "8600 libre"
getent hosts fleetflow.52-165-89-25.nip.io          # debe responder 52.165.89.25
sudo apt install -y postgresql-16-postgis-3
sudo mkdir -p /opt/fleetflow && sudo chown azureuser /opt/fleetflow
df -h /
```

Espacio: la imagen de FleetFlow ocupa alrededor de 1 GB. Si se necesita más, `docker builder prune` borra solo la
caché de compilaciones (las aplicaciones siguen funcionando; la próxima compilación tarda más). Lo decide Juan.

## Paso 3. Llevar FleetFlow a la VM (desde el PC, en `D:\Obras\FleetFlow`)

En **cmd** (no PowerShell: PowerShell daña los datos binarios al pasarlos por `|`):

```bat
cd /d D:\Obras\FleetFlow
backend\.venv\Scripts\python backend\manage.py tailwind build
docker build -f deploy/Dockerfile -t fleetflow:piloto-1 .
docker save fleetflow:piloto-1 | ssh azureuser@52.165.89.25 docker load
scp -r deploy/compose.prod.yml deploy/compose.vm-azure.yml deploy/env.prueba-ip.example deploy/nginx deploy/postgres deploy/scripts azureuser@52.165.89.25:/opt/fleetflow/
```

La imagen pasa directo a Docker de la VM, sin archivos temporales. No copiar `deploy/.env.prod`, `deploy/certs/` ni
`deploy/backups/`: son de la prueba local.

## Paso 4. Configurar (en la VM)

```bash
cd /opt/fleetflow
cp env.prueba-ip.example .env.prod && chmod 600 .env.prod
for v in DJANGO_SECRET_KEY POSTGRES_SUPERUSER_PASSWORD APP_DB_PASSWORD S3_ACCESS_KEY S3_SECRET_KEY; do
  sed -i "s|^$v=$|$v=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')|" .env.prod
done
sed -i "s|^ADMIN_URL=$|ADMIN_URL=consola-$(python3 -c 'import secrets; print(secrets.token_hex(6))')/|" .env.prod
grep -E '^(SERVER_NAME|ADMIN_URL|EMAIL_MODE)=' .env.prod
alias ffc='docker compose -f compose.prod.yml -f compose.vm-azure.yml --env-file .env.prod'
```

Guardar la línea `ADMIN_URL` (ruta de la consola) en el gestor de contraseñas. El `alias ffc` se repite en cada
sesión SSH nueva.

## Paso 5. Base de datos (en la VM)

La aplicación entra con un usuario **sin** superusuario ni permiso para saltarse el aislamiento entre empresas;
solo las copias de seguridad usan el usuario administrador.

```bash
cd /opt/fleetflow
v() { grep -E "^$1=" .env.prod | tail -1 | cut -d= -f2-; }
sudo -u postgres psql -v admin_user="$(v POSTGRES_SUPERUSER)" -v admin_pass="$(v POSTGRES_SUPERUSER_PASSWORD)" \
  -v app_user="$(v APP_DB_USER)" -v app_pass="$(v APP_DB_PASSWORD)" -v app_db="$(v APP_DB_NAME)" \
  -f postgres/preparar-base-externa.sql            # termina con "Base fleetflow lista con PostGIS ..."
PGHBA=$(sudo -u postgres psql -Atc 'show hba_file')
printf '%s\n' \
  "host    fleetflow       fleetflow_app     172.28.60.0/24    scram-sha-256" \
  "host    all             fleetflow_admin   172.28.60.0/24    scram-sha-256" | sudo tee -a "$PGHBA"
sudo -u postgres psql -Atc 'select pg_reload_conf()'
```

Solo se autoriza la red propia de FleetFlow (`172.28.60.0/24`). PostgreSQL ya escucha en todas las direcciones;
el puerto 5432 debe seguir **cerrado** en las reglas de red de Azure.

## Paso 6. Arrancar FleetFlow (en la VM)

```bash
cd /opt/fleetflow
ffc up -d
ffc ps                         # todo "running"/"healthy"; migrate "exited (0)"
curl -sI http://127.0.0.1:8600/health/ready | head -1      # HTTP/1.1 200
```

## Paso 7. Publicarlo con HTTPS (en la VM)

```bash
sudo cp /opt/fleetflow/nginx/vm-fleetflow.conf /etc/nginx/sites-available/fleetflow
sudo ln -s /etc/nginx/sites-available/fleetflow /etc/nginx/sites-enabled/fleetflow
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d fleetflow.52-165-89-25.nip.io --redirect
curl -sI https://fleetflow.52-165-89-25.nip.io/health/ready | head -1
cd /opt/fleetflow && ffc exec web python manage.py check --deploy
```

`check --deploy` muestra tres avisos esperados en esta prueba: `fleetflow.W001` (teselas públicas de
OpenStreetMap), `fleetflow.W002` (sin correos de alertas) y `fleetflow.W003` (correo en modo consola).

Desde el PC, `https://fleetflow.52-165-89-25.nip.io/app/` debe abrir con candado.

## Paso 8. Usuarios

```bash
cd /opt/fleetflow && ffc exec web python manage.py crear_staff --email <correo> --superadmin
```

La contraseña y el código de la app autenticadora salen una sola vez. Luego, en
`https://fleetflow.52-165-89-25.nip.io/<ADMIN_URL>`, crear la empresa de prueba y a su Dueño con **contraseña
temporal** (sin correo real). Si alguna función envía un correo, su contenido se lee con
`ffc logs web | grep -A30 "Subject:"`; esos registros tienen enlaces de acceso, no compartirlos.

## Paso 9. App en el Samsung Galaxy A54 (en el PC)

Igual que la sección 4 de `01-guia-piloto.md`, con la llave de `D:\Obras\FleetFlow-llaves` y:

```powershell
$env:FF_PRODUCCION = "1"
$env:FF_API_BASE_URL = "https://fleetflow.52-165-89-25.nip.io/api/v1"
```

No se usa `FF_ALLOW_CLEARTEXT`. Si el A54 tiene una versión de prueba anterior, desinstalarla primero (otra llave).

## Mantenimiento

- Copias: el contenedor `backup` copia cada día la base `fleetflow` y los archivos a `/opt/fleetflow/backups`
  (7 días). Verificación semanal: `ffc exec backup bash /scripts/restore.sh verificar`.
- Espacio: revisar `df -h /` cada semana; el disco de la VM está al 84 %.
- Actualizar: nueva imagen con el paso 3 (otra etiqueta en `FF_VERSION`) y `ffc up -d`.
- Apagar la prueba sin borrar nada: `ffc stop`. Quitarla del todo: `ffc down`, borrar el sitio de Nginx y, si se
  decide, la base `fleetflow` (no se puede deshacer).

## Costos

Ninguno adicional: la VM, su disco y su IP ya existen. nip.io, Let's Encrypt, Docker, OpenStreetMap y MapLibre son
gratuitos. Google Maps no se activa.
