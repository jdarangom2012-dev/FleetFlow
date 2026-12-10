# Publicar FleetFlow AI en Google Play

Para NautilusTech. Juan hace cada paso en Play Console y responde con un pantallazo; Claude prepara los archivos.
Nada se publica para el público sin la decisión de Juan.

## Situación (6-dic-2026)

| Tema | Estado |
|---|---|
| Cuenta de Play Console | Aprobada, **cuenta de organización** (NautilusTech). No aplica la regla de 12 testers por 14 días, que es solo para cuentas personales nuevas |
| Nivel de Android | La app apunta a Android 16 (API 36), el mínimo que Google exige a apps nuevas desde el 31-ago-2026 |
| Servidor | `https://fleetflow.52-165-89-25.nip.io` responde con HTTPS válido |
| Firma | Llave de carga en `D:\Obras\FleetFlow-llaves` (fuera de Git). Google guarda la llave final de la app (Firma de apps de Play) |
| Archivos | Ficha: `03-ficha-tienda.md`. Contenido y seguridad de datos: `04-contenido-app.md`. Política: `02-politica-privacidad.md`. Gráficos: `graficos/` |

## Ruta recomendada

1. **Prueba interna** (hasta 100 personas, disponible en minutos): Juan y la empresa del piloto.
2. **Prueba cerrada** (opcional): si más empresas prueban antes del lanzamiento.
3. **Producción**: cuando el piloto termine bien. La primera revisión de Google puede tardar varios días.

## Pasos

### Antes de Play Console (Claude + Juan)
1. Juan autoriza los ajustes de la app (permisos bloqueados y texto del aviso de ubicación) y las páginas públicas
   `/privacidad/` y `/eliminar-cuenta/`.
2. Juan publica la nueva versión del servidor en la VM (comandos en el informe de la entrega).
3. Claude compila el AAB firmado con `bash scripts/compilar_aab.sh` (Git Bash, en `mobile/`): queda en
   `mobile/dist-aab/fleetflow-1.0.0-1.aab` (carpeta ignorada por Git).
4. Juan crea en la consola del piloto una **empresa de demostración** con un conductor y un servicio asignado (datos
   ficticios) para la revisión de Google.

### Publicar las páginas de privacidad en la VM (Juan)

Es el mismo procedimiento de `docs/sprint-piloto/05-azure-sin-dominio.md` paso 3, con una etiqueta nueva. En la VM,
`grep FF_VERSION /opt/fleetflow/.env.prod` dice la actual; usar la siguiente (hoy la VM tiene `piloto-3`; esta es `piloto-4`).

En **cmd** del PC:
```bat
cd /d D:\Obras\FleetFlow
backend\.venv\Scripts\python backend\manage.py tailwind build
docker build -f deploy/Dockerfile -t fleetflow:piloto-4 .
docker save fleetflow:piloto-4 | ssh azureuser@52.165.89.25 docker load
```
En la VM:
```bash
cd /opt/fleetflow
sed -i 's/^FF_VERSION=.*/FF_VERSION=piloto-4/' .env.prod
alias ffc='docker compose -f compose.prod.yml -f compose.vm-azure.yml --env-file .env.prod'
ffc up -d && ffc ps
curl -s -o /dev/null -w "%{http_code}\n" https://fleetflow.52-165-89-25.nip.io/privacidad/        # 200
curl -s -o /dev/null -w "%{http_code}\n" https://fleetflow.52-165-89-25.nip.io/eliminar-cuenta/   # 200
```
Si algo falla, volver a la etiqueta anterior en `FF_VERSION` y repetir `ffc up -d`.

### En Play Console (Juan)
5. **Crear app**: nombre `FleetFlow AI`, idioma Español (Latinoamérica), App, Gratis; aceptar las declaraciones.
6. **Configurar la app** (lista "Configura tu app" del panel): llenar cada sección con `04-contenido-app.md`.
7. **Ficha principal**: textos y gráficos de `03-ficha-tienda.md`.
8. **Prueba interna > Crear lista de testers** con los correos Gmail de los probadores.
9. **Crear versión**: aceptar Firma de apps de Play (opción recomendada por Google), subir el AAB, nombre de versión
   `1.0.0 (1)`, notas "Primera versión para el piloto". Revisar y **Iniciar lanzamiento en prueba interna**.
10. Copiar el **enlace de participación** y enviarlo a los probadores; lo abren en el celular, aceptan y descargan.
11. Grabar el video del servicio en primer plano (guion en `04-contenido-app.md` §8), subirlo a YouTube como **no
    listado** y completar la declaración.

### Para producción (más adelante)
12. Países: Colombia. Producción > Crear versión con el mismo AAB (o uno nuevo). Enviar a revisión.

## Cada actualización
- Subir `versionCode` en 1 (y `version` si cambia la funcionalidad) en `mobile/app.json`.
- Compilar con la misma llave de carga. Si se pierde la llave de carga, Google permite cambiarla desde Play Console
  (Integridad de la app), pero toma unos días.

## Fuentes consultadas (6-dic-2026)
- Requisito de pruebas para cuentas personales nuevas: https://support.google.com/googleplay/android-developer/answer/14151465
- Nivel de API objetivo: https://support.google.com/googleplay/android-developer/answer/11926878
- Servicios en primer plano: https://support.google.com/googleplay/android-developer/answer/13392821
