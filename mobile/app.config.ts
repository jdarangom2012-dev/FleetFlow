import type { ConfigContext, ExpoConfig } from "expo/config";

// eslint-disable-next-line @typescript-eslint/no-require-imports
const { releaseProblems, withReleaseSigning } = require("./plugins/release");

/**
 * Configuración por ambiente (desarrollo / pruebas / producción). Sin secretos.
 * - FF_API_BASE_URL: URL de la API (por defecto el servidor de desarrollo visto desde el emulador Android).
 * - FF_ALLOW_CLEARTEXT=1: SOLO para builds de desarrollo contra http://; producción exige HTTPS.
 * - FF_PRODUCCION=1: compilación de producción; exige HTTPS y la llave de firma propia (plugins/release.js).
 */
export default ({ config }: ConfigContext): ExpoConfig => {
  const problems: string[] = releaseProblems(process.env);
  if (problems.length) throw new Error(`Compilación de producción rechazada:\n- ${problems.join("\n- ")}`);
  return withReleaseSigning({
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
};
