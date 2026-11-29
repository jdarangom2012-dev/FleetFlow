# FleetFlow AI · App móvil (Sprint 02)

React Native + Expo SDK 58 + TypeScript. Offline-first:
- Base SQLite cifrada con SQLCipher, una por usuario y empresa.
- Outbox transaccional y sincronización automática con el backend.

## Desarrollo
```powershell
cd D:\Obras\FleetFlow\mobile
npm install
npx jest                     # pruebas (motor sobre SQLite real de Node 24, pantallas con RNTL)
npx tsc --noEmit             # tipos
```
Prueba de integración contra el backend real (servidor en 127.0.0.1:8010 y `manage.py datos_demo`):
```powershell
$env:FF_API_URL="http://127.0.0.1:8010/api/v1"; npx jest src/sync/integration
```

## Compilación Android de desarrollo (APK)
```powershell
$env:FF_ALLOW_CLEARTEXT="1"          # SOLO desarrollo (http). Producción exige HTTPS.
npx expo prebuild --platform android
cd android; .\gradlew.bat assembleRelease -PreactNativeArchitectures=x86_64
```
- El emulador llega al servidor del equipo en `10.0.2.2:8010` (agrega `10.0.2.2` a `DJANGO_ALLOWED_HOSTS` en `.env`).
- `scripts/evidencias_android.py` recorre el flujo sin conexión en el emulador y toma las capturas.
- **iOS**: requiere Mac o EAS Build, que es un servicio de pago y necesita autorización.
