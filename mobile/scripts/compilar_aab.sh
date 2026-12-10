#!/usr/bin/env bash
# Compila el AAB firmado para Google Play (build local, sin EAS).
# Uso (Git Bash, desde D:\Obras\FleetFlow\mobile):  bash scripts/compilar_aab.sh
# La llave y sus claves se leen de D:\Obras\FleetFlow-llaves\firma.env y nunca se imprimen.
set -euo pipefail
cd "$(dirname "$0")/.."

LLAVES="${FF_LLAVES:-/d/Obras/FleetFlow-llaves/firma.env}"
set -a
# shellcheck disable=SC1090
source <(sed 's/\r$//' "$LLAVES")
set +a
export FF_PRODUCCION=1
export FF_API_BASE_URL="${FF_API_BASE_URL:-https://fleetflow.52-165-89-25.nip.io/api/v1}"
unset FF_ALLOW_CLEARTEXT
export NODE_ENV=production

VERSION=$(node -p "require('./app.json').expo.version")
CODIGO=$(node -p "require('./app.json').expo.android.versionCode")

npx expo prebuild --platform android --no-install
(cd android && ./gradlew --stop >/dev/null 2>&1 || true)
(cd android && ./gradlew bundleRelease -PreactNativeArchitectures=arm64-v8a,armeabi-v7a,x86_64)

mkdir -p dist-aab
DESTINO="dist-aab/fleetflow-${VERSION}-${CODIGO}.aab"
cp android/app/build/outputs/bundle/release/app-release.aab "$DESTINO"
echo "AAB listo: $DESTINO (API: $FF_API_BASE_URL)"
