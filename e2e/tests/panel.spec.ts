import { expect, test, type Page } from "@playwright/test";
import { EVIDENCE, cred, freshTotp } from "./helpers";

async function loginPanel(page: Page, email: string) {
  const c = cred(email);
  await page.goto("/app/ingresar/");
  await page.fill("#id_email", c.email);
  await page.fill("#id_password", c.password);
  await page.getByRole("button", { name: "Ingresar" }).click();
  if (c.otpauth) {
    await expect(page.getByRole("heading", { name: "Verificación en dos pasos" })).toBeVisible();
    await page.fill("#id_code", await freshTotp(c.otpauth));
    await page.getByRole("button", { name: "Verificar" }).click();
  }
}

for (const scheme of ["light", "dark"] as const) {
  test.describe(`panel (${scheme})`, () => {
    test.use({ colorScheme: scheme });

    test(`login y dashboard del Dueño (${scheme})`, async ({ page }) => {
      await page.goto("/app/ingresar/");
      await expect(page.getByText("Pide una invitación")).toBeVisible();
      await page.screenshot({ path: `${EVIDENCE}/panel-login-${scheme}.png` });
      await loginPanel(page, "dueno@transportes-ejemplo.test");
      await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
      await page.screenshot({ path: `${EVIDENCE}/panel-dashboard-${scheme}.png` });
      await page.getByRole("link", { name: "Suscripción y licencias" }).click();
      await expect(page.getByText("Solo NautilusTech puede modificar")).toBeVisible();
      await page.screenshot({ path: `${EVIDENCE}/panel-suscripcion-${scheme}.png`, fullPage: true });
    });
  });
}

test("usuarios: invitar con HTMX y ayuda contextual", async ({ page }) => {
  await loginPanel(page, "dueno@transportes-ejemplo.test");
  await page.getByRole("link", { name: "Usuarios" }).click();
  await page.getByRole("button", { name: "Ayuda: Roles" }).click();
  await expect(page.locator(".ff-tooltip")).toBeVisible();
  await page.screenshot({ path: `${EVIDENCE}/panel-usuarios-ayuda.png` });
  const email = `invitado.${Date.now()}@transportes-ejemplo.test`;
  await page.fill("#id_email", email);
  await page.getByLabel("Conductor").check();
  await page.getByRole("button", { name: "Enviar invitación" }).click();
  await expect(page.getByText(`Invitación enviada a ${email}`)).toBeVisible();
  await page.screenshot({ path: `${EVIDENCE}/panel-usuarios-invitacion.png`, fullPage: true });
});

test("conductor: menú limitado por rol", async ({ page }) => {
  await loginPanel(page, "conductor@transportes-ejemplo.test");
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Usuarios" })).toHaveCount(0);
  await page.screenshot({ path: `${EVIDENCE}/panel-conductor.png` });
});

test("empresa suspendida: banner y solo lectura", async ({ page }) => {
  await loginPanel(page, "conductor@viajes-ficticios.test");
  await expect(page.getByText("Suscripción suspendida:")).toBeVisible();
  await page.screenshot({ path: `${EVIDENCE}/panel-suspendida.png` });
});

test("vista móvil del panel", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await loginPanel(page, "dueno@transportes-ejemplo.test");
  await expect(page.getByRole("button", { name: "Menú" })).toBeVisible();
  await page.screenshot({ path: `${EVIDENCE}/panel-movil.png` });
});

test("dispositivos: último estado reportado por cada teléfono (Sprint 02)", async ({ page }) => {
  await loginPanel(page, "dueno@transportes-ejemplo.test");
  await page.getByRole("link", { name: "Dispositivos" }).click();
  await expect(page.getByText("último estado que reportó")).toBeVisible();
  await expect(page.getByText("conductor@transportes-ejemplo.test").first()).toBeVisible();
  await page.screenshot({ path: `${EVIDENCE.replace("sprint-01", "sprint-02")}/panel-dispositivos.png`, fullPage: true });
});
