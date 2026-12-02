# Guía del piloto de FleetFlow AI

Para NautilusTech. Piloto propuesto: una empresa amiga, 3 a 5 vehículos, 2 semanas, sin cobro.
Nada de esta guía se ejecuta sin la autorización de Juan para contratar el servidor y el dominio
(ver `02-cotizaciones.md`).

## 1. Antes de empezar

| Qué | Quién | Listo cuando |
|---|---|---|
| Servidor Linux (Ubuntu 24.04, 2 vCPU y 4 GB como mínimo) con Docker y Docker Compose | NautilusTech contrata | Se entra por SSH con llave, sin contraseña |
| Dominio con un registro A hacia la IP del servidor | NautilusTech contrata | `ping app.<dominio>` responde la IP del servidor |
| Cuenta de correo saliente SMTP (Brevo gratuito) | NautilusTech crea | Se tienen servidor, puerto, usuario y clave |
| Empresa piloto con autorización de tratamiento de datos firmada (Ley 1581: incluye ubicación de conductores y el servidor fuera de Colombia) | NautilusTech y la empresa | Documento firmado guardado |
| Monitoreo de caída en UptimeRobot hacia `https://app.<dominio>/health/ready` | NautilusTech | Llega un correo de prueba |

Cortafuegos del servidor: solo 22 (SSH), 80 y 443 abiertos.

## 2. Instalación del servidor

En el equipo de desarrollo:

1. Compilar la hoja de estilos del panel: `backend/.venv/Scripts/python backend/manage.py tailwind build`.
2. Construir la imagen: `docker build -f deploy/Dockerfile -t fleetflow:piloto-1 .`
3. Llevarla al servidor sin publicarla en ningún registro:
   `docker save fleetflow:piloto-1 | gzip > fleetflow-piloto-1.tar.gz`, copiar con `scp` y en el servidor
   `gunzip -c fleetflow-piloto-1.tar.gz | docker load`.
4. Copiar la carpeta `deploy/` al servidor (por ejemplo a `/opt/fleetflow`).

En el servidor, dentro de `/opt/fleetflow`:

5. `cp env.prod.example .env.prod && chmod 600 .env.prod` y llenar cada valor. Cada secreto se genera con
   `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`. Nunca copiar valores de desarrollo.
6. Certificado HTTPS con Let's Encrypt (la primera vez, antes de arrancar Nginx):
   `docker run --rm -p 80:80 -v ./certs-le:/etc/letsencrypt certbot/certbot certonly --standalone -d app.<dominio> --agree-tos -m <correo>`
   y luego enlazar `certs/fullchain.pem` y `certs/privkey.pem` a los archivos de `certs-le/live/app.<dominio>/`.
   La renovación (cada 60 días) usa la carpeta `/.well-known/acme-challenge/` que Nginx ya publica.
7. Arrancar: `docker compose -f compose.prod.yml --env-file .env.prod up -d`.
   El servicio `migrate` aplica las migraciones, publica los estáticos y crea el bucket privado; luego arrancan
   la aplicación, las tareas y Nginx.
8. Verificar: `curl -I https://app.<dominio>/health/ready` debe responder 200, y
   `docker compose -f compose.prod.yml exec web python manage.py check --deploy` no debe mostrar avisos de seguridad.

## 3. Alta de NautilusTech y de la empresa piloto

1. Crear el superadministrador:
   `docker compose -f compose.prod.yml exec web python manage.py crear_staff --email <correo> --superadmin`.
   La contraseña y el código para la app autenticadora se muestran una sola vez: guardarlos en el gestor de
   contraseñas.
2. Entrar a la consola en `https://app.<dominio>/<ADMIN_URL>` con contraseña y código.
3. Crear la empresa piloto, su suscripción (Plan Profesional, máximo de vehículos del piloto, fecha de fin a 2 semanas
   y sin cobro) y asociar al Dueño o Administrador con "Usuario y contraseña" (contraseña temporal).
4. El Dueño entra al panel en `https://app.<dominio>/app/`, cambia su contraseña, registra vehículos, conductores y
   clientes, e invita a los conductores.

## 4. App Android de producción

En el equipo de desarrollo, con la llave propia (guardada fuera del repositorio, en `D:\Obras\FleetFlow-llaves`):

1. Cargar las variables de `firma.env` y además `FF_PRODUCCION=1` y
   `FF_API_BASE_URL=https://app.<dominio>/api/v1`.
2. `npx expo prebuild --platform android --no-install` y luego
   `./gradlew assembleRelease -PreactNativeArchitectures=arm64-v8a,armeabi-v7a`.
   La compilación se rechaza si la URL no es HTTPS público o si falta la llave.
3. Los celulares que tengan una versión de prueba de la app deben desinstalarla primero: la de producción está
   firmada con otra llave y Android no la instala encima.
4. Entregar el APK a los conductores por un canal privado (no publicarlo). Para instalarlo deben permitir
   "instalar apps desconocidas" desde el navegador o la app de archivos.

**La llave de firma no se puede perder**: sin ella no se pueden instalar actualizaciones sobre la app ya instalada.
Guardar `fleetflow-upload.jks` y sus claves en el gestor de contraseñas y en una segunda copia fuera del equipo.

## 5. Capacitación (1 hora con la empresa)

- Dueño y despachador: crear servicios, asignar conductor y vehículo, ver el mapa en tiempo real, aprobar gastos y
  descargar el reporte de Excel.
- Conductores: entrar a la app, iniciar y terminar un servicio, registrar un gasto con foto, reportar una novedad y
  qué pasa sin señal (todo queda en el celular y se envía solo al volver la conexión).
- Entregar el manual ilustrado (`docs/manual.html`).

## 6. Durante las dos semanas

| Cuándo | Qué revisa NautilusTech |
|---|---|
| Cada día | Correo de alertas de errores; que llegó la copia de seguridad (la tarea avisa si tiene más de 26 horas) |
| Cada semana | `docker compose -f compose.prod.yml exec backup bash /scripts/restore.sh verificar` debe decir "RESTAURACIÓN VERIFICADA"; espacio en disco (`df -h`) |
| Cada semana | Llamada de 15 minutos con la empresa: qué funcionó, qué no, qué falta |

Soporte: un número de WhatsApp de NautilusTech en horario hábil. Los errores se reportan con la hora y, si aparece,
el identificador de la solicitud.

## 7. Si algo falla

- **La aplicación no responde**: `docker compose -f compose.prod.yml ps` y `docker compose -f compose.prod.yml logs --tail 200 web`.
  Reiniciar con `docker compose -f compose.prod.yml restart web`.
- **Volver a la versión anterior**: cambiar `FF_VERSION` en `.env.prod` a la imagen anterior y repetir `up -d`.
  Si la versión nueva traía migraciones, restaurar la copia previa (siguiente punto).
- **Recuperar la base**: detener `web worker beat`, ejecutar
  `docker compose -f compose.prod.yml exec -e CONFIRMAR=REEMPLAZAR backup bash /scripts/restore.sh reemplazar db-<fecha>.dump`
  y volver a arrancar. La base anterior queda renombrada hasta confirmar que todo está bien.
- **Recuperar archivos**: detener `s3`, vaciar su volumen y descomprimir ahí `archivos-<fecha>.tar.gz`.

## 8. Criterios de éxito del piloto

| Criterio | Meta |
|---|---|
| Disponibilidad medida por UptimeRobot | 99 % o más |
| Servicios registrados de principio a fin en la app | 80 % o más de los servicios reales de la empresa |
| Gastos registrados desde la app | La empresa deja de usar su planilla para los vehículos del piloto |
| Posiciones perdidas por falta de señal | Ninguna (se envían al volver la conexión) |
| Errores sin resolver al final | Ninguno crítico |
| Opinión de la empresa | Estaría dispuesta a pagar el plan elegido |

## 9. Al terminar

- Si la empresa continúa: pasar la suscripción a cobro desde la consola, con su autorización escrita.
- Si no continúa: entregarle la exportación en Excel de sus datos y, si lo pide, borrar su información según la
  política de tratamiento de datos. Suspender la suscripción no borra el historial.
- Informe del piloto con las métricas de la sección 8 y la decisión de seguir a clientes pagos.
