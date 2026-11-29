import { defineConfig } from "@playwright/test";

// Requiere el servidor de desarrollo en FF_BASE_URL y datos de `python manage.py datos_demo`.
export default defineConfig({
  testDir: "./tests",
  timeout: 120_000,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.FF_BASE_URL ?? "http://127.0.0.1:8010",
    channel: "chrome", // navegador instalado en el equipo; no se descarga Chromium
    locale: "es-CO",
    timezoneId: "America/Bogota",
    viewport: { width: 1366, height: 860 },
    deviceScaleFactor: 2,
  },
});
