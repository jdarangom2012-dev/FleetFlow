import { expect, test, type Page } from "@playwright/test";
import { EVIDENCE, cred, freshTotp } from "./helpers";

// Sprint 08: documentos, mantenimiento e incidentes. Datos ficticios de `datos_demo`.
const OUT = EVIDENCE.replace("sprint-01", "sprint-08");
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==", "base64");

async function login(page: Page, email = "dueno@transportes-ejemplo.test") {
  const c = cred(email);
  await page.goto("/app/ingresar/");
  await page.fill("#id_email", c.email);
  await page.fill("#id_password", c.password);
  await page.getByRole("button", { name: "Ingresar" }).click();
  await page.fill("#id_code", await freshTotp(c.otpauth!));
  await page.getByRole("button", { name: "Verificar" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
}

const inDays = (n: number) => new Date(Date.now() + n * 86_400_000).toISOString().slice(0, 10);

for (const scheme of ["light", "dark"] as const) {
  test.describe(scheme, () => {
    test.use({ colorScheme: scheme });
    test(`documentos y mantenimiento (${scheme})`, async ({ page }) => {
      await login(page);
      await page.getByRole("link", { name: "Documentos" }).click();
      await expect(page.getByRole("heading", { name: /Requieren atención/ })).toBeVisible();
      await page.getByRole("button", { name: "Ayuda: Documentos" }).hover();
      await expect(page.locator(".ff-tooltip")).toContainText("RUNT");
      await page.screenshot({ path: `${OUT}/panel-documentos-${scheme}.png`, fullPage: true });
      await page.getByRole("link", { name: "Mantenimiento" }).click();
      await expect(page.getByText("⛔ Vencido").first()).toBeVisible();
      await page.screenshot({ path: `${OUT}/panel-mantenimiento-${scheme}.png`, fullPage: true });
    });
  });
}

test("registrar un documento con archivo y abrirlo", async ({ page }) => {
  await login(page);
  await page.goto("/app/documentos/");
  const name = `Permiso ${Date.now() % 100000}`;
  await page.selectOption("#id_subject", { label: "ABC123" });
  await page.selectOption("#id_type", "OTRO");
  await page.fill("#id_name", name);
  await page.fill("#id_expires_at", inDays(200));
  await page.setInputFiles("#id_file", { name: "permiso.png", mimeType: "image/png", buffer: PNG });
  await page.getByRole("button", { name: "Guardar documento" }).click();
  const row = page.getByRole("row", { name: new RegExp(name) });
  await expect(row).toContainText("Al día");
  const href = await row.getByRole("link", { name: "Ver" }).getAttribute("href");
  const r = await page.request.get(href!);
  expect(r.headers()["content-type"]).toBe("image/png");
  await row.getByText("Anular").first().click();
  await row.getByPlaceholder("Motivo").fill("Prueba");
  await row.getByRole("button", { name: "Anular" }).click();
  await expect(page.getByText("Documento anulado.")).toBeVisible();
});

test("archivo que no es foto ni PDF se rechaza con motivo", async ({ page }) => {
  await login(page);
  await page.goto("/app/documentos/");
  await page.selectOption("#id_subject", { label: "ABC123" });
  await page.selectOption("#id_type", "OTRO");
  await page.fill("#id_name", "Malo");
  await page.fill("#id_expires_at", inDays(10));
  await page.setInputFiles("#id_file", { name: "x.pdf", mimeType: "application/pdf", buffer: Buffer.from("<html>") });
  await page.getByRole("button", { name: "Guardar documento" }).click();
  await expect(page.getByText("Solo se aceptan fotos JPEG o PNG y archivos PDF.")).toBeVisible();
});

test("orden: el vehículo entra al taller y vuelve al cerrar", async ({ page }) => {
  await login(page);
  await page.goto("/app/mantenimiento/");
  const title = `Frenos ${Date.now() % 100000}`;
  await page.selectOption("#id_o-vehicle", { label: "GHI789" });
  await page.fill("#id_o-title", title);
  await page.locator("section", { hasText: "Orden correctiva" }).getByRole("button", { name: "Crear orden" }).click();
  await page.getByRole("link", { name: new RegExp(title) }).click();
  await page.getByRole("button", { name: "Iniciar orden" }).click();
  await expect(page.getByText(/En taller ·/)).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-orden.png`, fullPage: true });
  await page.fill("#id_cost_cop", "180000");
  await page.getByRole("button", { name: "Cerrar orden" }).click();
  await expect(page.getByText("$180.000")).toBeVisible();
  await expect(page.getByText(/Activo ·/)).toBeVisible();
});

test("incidente: gestión, cierre y orden", async ({ page }) => {
  await login(page);
  await page.goto("/app/incidentes/");
  await page.screenshot({ path: `${OUT}/panel-incidentes.png`, fullPage: true });
  await page.selectOption("#id_vehicle", { label: "DEF456" });
  const text = `Ruido ficticio en el freno ${Date.now() % 100000}`;
  await page.fill("#id_description", text);
  await page.getByRole("button", { name: "Reportar incidente" }).click();
  await page.fill("#nt", "Se llamó al taller");
  await page.selectOption("#to", "EN_GESTION");
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByText("Abierta → En gestión")).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-incidente.png`, fullPage: true });
  await page.fill("#nt", "Reparado");
  await page.selectOption("#to", "CERRADA");
  await page.getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByText("En gestión → Cerrada")).toBeVisible();
});

test("Esencial incluye documentos y mantenimiento", async ({ page }) => {
  await login(page, "dueno@rutas-demo.test");
  for (const u of ["documentos", "mantenimiento", "incidentes"]) expect((await page.goto(`/app/${u}/`))!.status()).toBe(200);
});

test("en celular sin desbordar", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page);
  for (const u of ["documentos", "mantenimiento", "incidentes"]) {
    await page.goto(`/app/${u}/`);
    const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(over, u).toBeLessThanOrEqual(0);
  }
  await page.goto("/app/documentos/");
  await page.screenshot({ path: `${OUT}/panel-documentos-movil.png` });
});
