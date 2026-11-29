import type { ConfigContext, ExpoConfig } from "expo/config";

/**
 * Configuración por ambiente (desarrollo / pruebas / producción). Sin secretos.
 * - FF_API_BASE_URL: URL de la API (por defecto el servidor de desarrollo visto desde el emulador Android).
 * - FF_ALLOW_CLEARTEXT=1: SOLO para builds de desarrollo contra http://; producción exige HTTPS.
 */
export default ({ config }: ConfigContext): ExpoConfig => ({
  ...(config as ExpoConfig),
  plugins: [
    ...(config.plugins ?? []),
    ["expo-build-properties", { android: { usesCleartextTraffic: process.env.FF_ALLOW_CLEARTEXT === "1" } }],
  ],
  extra: {
    ...config.extra,
    apiBaseUrl: process.env.FF_API_BASE_URL ?? config.extra?.apiBaseUrl,
  },
});
