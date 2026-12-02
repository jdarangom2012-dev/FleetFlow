/**
 * Compilación de producción de la app (piloto y tiendas).
 *
 * FF_PRODUCCION=1 exige:
 *  - FF_API_BASE_URL con https:// (nunca http ni direcciones de desarrollo),
 *  - que no se pida tráfico sin cifrar (FF_ALLOW_CLEARTEXT),
 *  - la llave de firma propia por variables de entorno (la llave y sus claves nunca van a Git):
 *    FF_UPLOAD_STORE_FILE, FF_UPLOAD_STORE_PASSWORD, FF_UPLOAD_KEY_ALIAS, FF_UPLOAD_KEY_PASSWORD.
 */
const { withAppBuildGradle } = require("expo/config-plugins");

const SIGNING_VARS = ["FF_UPLOAD_STORE_FILE", "FF_UPLOAD_STORE_PASSWORD", "FF_UPLOAD_KEY_ALIAS", "FF_UPLOAD_KEY_PASSWORD"];

function releaseProblems(env) {
  if (env.FF_PRODUCCION !== "1") return [];
  const problems = [];
  const url = env.FF_API_BASE_URL ?? "";
  let parsed = null;
  try {
    parsed = new URL(url);
  } catch {
    parsed = null;
  }
  if (!parsed || parsed.protocol !== "https:") problems.push("FF_API_BASE_URL debe empezar por https://");
  else if (/^(localhost|127\.|10\.|192\.168\.|\[::1\])/.test(parsed.hostname)) problems.push("FF_API_BASE_URL no puede ser una dirección local");
  if (env.FF_ALLOW_CLEARTEXT === "1") problems.push("FF_ALLOW_CLEARTEXT no se permite en producción");
  for (const k of SIGNING_VARS) if (!env[k]) problems.push(`Falta ${k} (llave de firma)`);
  return problems;
}

// Sin FF_UPLOAD_STORE_FILE (compilaciones de prueba) el tipo release sigue firmado con la llave de depuración.
const SIGNING_BLOCK = `
        if (System.getenv("FF_UPLOAD_STORE_FILE")) {
            release {
                // Llave propia de FleetFlow AI: ruta y claves llegan por variables de entorno, nunca desde Git.
                storeFile file(System.getenv("FF_UPLOAD_STORE_FILE"))
                storePassword System.getenv("FF_UPLOAD_STORE_PASSWORD")
                keyAlias System.getenv("FF_UPLOAD_KEY_ALIAS")
                keyPassword System.getenv("FF_UPLOAD_KEY_PASSWORD")
            }
        }`;

function applySigning(gradle) {
  if (gradle.includes("FF_UPLOAD_STORE_FILE")) return gradle;
  let out = gradle.replace(/signingConfigs \{\n/, (m) => m + SIGNING_BLOCK.slice(1) + "\n");
  // Solo el tipo release cambia de llave; debug sigue con la de depuración.
  out = out.replace(/(release \{\n(?:(?!\n {8}\}).)*?)signingConfig signingConfigs\.debug/s, '$1signingConfig(System.getenv("FF_UPLOAD_STORE_FILE") ? signingConfigs.release : signingConfigs.debug)');
  return out;
}

function withReleaseSigning(config) {
  return withAppBuildGradle(config, (c) => {
    c.modResults.contents = applySigning(c.modResults.contents);
    return c;
  });
}

module.exports = { releaseProblems, applySigning, withReleaseSigning, SIGNING_VARS };
