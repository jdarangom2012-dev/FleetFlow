import { expect, test, type Page } from "@playwright/test";
import { EVIDENCE, cred, freshTotp } from "./helpers";

const OUT = EVIDENCE.replace("sprint-01", "sprint-03");

async function loginOwner(page: Page) {
  const c = cred("dueno@transportes-ejemplo.test");
  await page.goto("/app/ingresar/");
  await page.fill("#id_email", c.email);
  await page.fill("#id_password", c.password);
  await page.getByRole("button", { name: "Ingresar" }).click();
  await page.fill("#id_code", await freshTotp(c.otpauth!));
  await page.getByRole("button", { name: "Verificar" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
}

test("vehículos con contador de licencias y ayudas (Sprint 03)", async ({ page }) => {
  await loginOwner(page);
  await page.getByRole("link", { name: "Vehículos" }).click();
  await expect(page.getByText(/Licencias: \d+ de \d+ en uso/)).toBeVisible();
  await page.getByRole("button", { name: "Ayuda: Licencias" }).click();
  await expect(page.locator(".ff-tooltip")).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-vehiculos.png`, fullPage: true });
});

test("servicios: agenda, detalle con recorrido, asignación e historial", async ({ page }) => {
  await loginOwner(page);
  await page.getByRole("link", { name: "Servicios" }).click();
  await expect(page.getByRole("heading", { name: "Agenda" })).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-servicios.png`, fullPage: true });
  await page.locator("#contenido a.underline[href*='/app/servicios/']").first().click();
  await expect(page.getByRole("heading", { name: "Recorrido" })).toBeVisible();
  await expect(page.getByText("ABC123").first()).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-servicio-detalle.png`, fullPage: true });
});

test("conductores e inspecciones", async ({ page }) => {
  await loginOwner(page);
  await page.getByRole("link", { name: "Conductores" }).click();
  await expect(page.getByText("Persona Ficticia").first()).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-conductores.png`, fullPage: true });
  await page.getByRole("link", { name: "Inspecciones" }).click();
  await expect(page.getByRole("heading", { name: "Hallazgos críticos por resolver" })).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-inspecciones.png`, fullPage: true });
});
