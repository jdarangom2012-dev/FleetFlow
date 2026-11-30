# Prueba del GPS en tu celular Android

Todo queda en tu computador: no se publica nada. El celular usa el servidor local por el cable USB. Sin el cable, la app trabaja sin conexión, que es justo lo que queremos probar.

## 1. Preparar (una sola vez)
1. En el celular: Ajustes > Acerca del teléfono > toca 7 veces **Número de compilación**.
2. Ajustes > Opciones de desarrollador > activa **Depuración USB**.
3. Conecta el cable y acepta **Permitir depuración** en el celular.
4. En PowerShell:

```powershell
D:\Android\Sdk\platform-tools\adb.exe devices
```

```powershell
D:\Android\Sdk\platform-tools\adb.exe install -r D:\Obras\FleetFlow\mobile\dist-apk\fleetflow-sprint-07-arm64.apk
```

## 2. Encender el servidor y conectarlo al celular
Docker Desktop debe estar abierto.

```powershell
cd D:\Obras\FleetFlow; docker compose up -d
```

```powershell
cd D:\Obras\FleetFlow\backend; .\.venv\Scripts\python.exe manage.py preparar_prueba_gps
```

```powershell
cd D:\Obras\FleetFlow\backend; .\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8010
```

En otra ventana, cada vez que reconectes el cable:

```powershell
D:\Android\Sdk\platform-tools\adb.exe reverse tcp:8010 tcp:8010
```

`preparar_prueba_gps` deja un servicio nuevo asignado al conductor ficticio. Las credenciales están en `backend\.demo\credenciales.txt`.

## 3. Pruebas
Haz primero la A con el cable conectado: ingresa como conductor, abre el servicio, haz la inspección e inícialo.

| # | Qué hacer | Qué debe pasar | ✓/✗ |
|---|---|---|---|
| A | Iniciar el servicio y tocar **Aceptar y activar** | Pide permiso; «Mientras se usa la app». Queda «Ubicación activa» y una notificación | |
| B | Abrir `http://127.0.0.1:8010/app/mapa/` en el computador como Dueño | Aparece el vehículo en menos de 2 minutos | |
| C | Desconectar el cable, apagar la pantalla y caminar o ir en carro **como pasajero** 20 a 30 minutos | Al volver, Sincronizar muestra «Posiciones por enviar» mayor que cero | |
| D | Reconectar el cable y repetir `adb reverse` | Llega a cero. El Historial muestra el recorrido completo, sin saltos largos | |
| E | Con el servicio activo, deslizar la app para cerrarla y caminar 5 minutos | La notificación sigue. Si desaparece, anótalo: depende de la marca | |
| F | Activar el ahorro de batería y caminar 10 minutos | Anota si hay vacíos en el Historial | |
| G | Finalizar el servicio | La notificación desaparece y no llegan más posiciones | |

Anota: marca y modelo, versión de Android, batería al inicio y al final de C, y el número de **Vacíos** del Historial. Nunca manipules el celular mientras conduces.

## 4. Si la marca corta la ubicación
Samsung, Xiaomi, Huawei, Oppo y Vivo limitan apps en segundo plano. Ajustes > Aplicaciones > FleetFlow AI > Batería > **Sin restricciones**, y repite E y F.
