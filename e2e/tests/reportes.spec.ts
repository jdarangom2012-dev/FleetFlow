import { expect, test, type Page } from "@playwright/test";
import { EVIDENCE, cred, freshTotp } from "./helpers";

// Sprint 06: dashboard, reportes y Excel. Requiere `datos_demo` (seis meses de viajes ficticios).
const OUT = EVIDENCE.replace("sprint-01", "sprint-06");

async function login(page: Page, email: string) {
  const c = cred(email);
  await page.goto("/app/ingresar/");
  await page.fill("#id_email", c.email);
  await page.fill("#id_password", c.password);
  await page.getByRole("button", { name: "Ingresar" }).click();
  await page.fill("#id_code", await freshTotp(c.otpauth!));
  await page.getByRole("button", { name: "Verificar" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
}

for (const scheme of ["light", "dark"] as const) {
  test.describe(scheme, () => {
    test.use({ colorScheme: scheme });
    test(`dashboard operativo y financiero (${scheme})`, async ({ page }) => {
      await login(page, "dueno@transportes-ejemplo.test");
      await expect(page.getByRole("heading", { name: /Finanzas/ })).toBeVisible();
      await expect(page.locator(".ff-mark")).toHaveCount(6);
      await page.locator(".ff-mark").nth(3).hover();
      await expect(page.locator(".ff-tooltip")).toContainText("margen");
      await page.screenshot({ path: `${OUT}/panel-dashboard-${scheme}.png`, fullPage: true });
      await page.keyboard.press("Escape");
      await page.locator(".ff-mark").nth(5).focus(); // también con teclado
      await expect(page.locator(".ff-tooltip")).toBeVisible();
    });
  });
}

test("reportes: rentabilidad, conciliación y descarga a Excel", async ({ page }) => {
  await login(page, "dueno@transportes-ejemplo.test");
  await page.getByRole("link", { name: "Reportes" }).click();
  await expect(page.getByRole("heading", { name: "Rentabilidad por cliente" })).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-reportes.png`, fullPage: true });
  for (const [code, name] of [
    ["vehiculos", "Rentabilidad por vehículo"],
    ["viajes", "Rentabilidad por viaje"],
    ["clientes", "Rentabilidad por cliente"],
    ["comparativo", "Comparativo con el periodo anterior"],
  ]) {
    await page.goto(`/app/reportes/${code}/`);
    await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
    await page.screenshot({ path: `${OUT}/panel-reporte-${code}.png`, fullPage: true });
  }
  await page.goto("/app/reportes/vehiculos/");
  await expect(page.getByRole("heading", { name: "Conciliación" })).toBeVisible();
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Exportar a Excel" }).click()]);
  expect(file.suggestedFilename()).toMatch(/^fleetflow-vehiculos-\d{8}-\d{8}\.xlsx$/);
});

test("Esencial: reportes básicos sí, avanzados con candado", async ({ page }) => {
  await login(page, "dueno@rutas-demo.test");
  await page.goto("/app/reportes/");
  await expect(page.getByText("disponible desde el plan Profesional").first()).toBeVisible();
  await expect(page.getByRole("link", { name: "Abrir Rentabilidad por vehículo" })).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-reportes-esencial.png`, fullPage: true });
});

test("dashboard en celular sin desbordar", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, "dueno@transportes-ejemplo.test");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  await page.screenshot({ path: `${OUT}/panel-dashboard-movil.png` });
});
