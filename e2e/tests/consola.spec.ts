import { expect, test, type Page } from "@playwright/test";
import { EVIDENCE, cred, freshTotp } from "./helpers";

async function loginStaff(page: Page, email: string) {
  const c = cred(email);
  await page.goto("/nt-admin/login/");
  await page.fill("#id_username", c.email);
  await page.fill("#id_password", c.password);
  await page.fill("#id_otp_token", await freshTotp(c.otpauth!));
  await page.click("button[type=submit]");
  await expect(page.getByRole("heading", { name: "Inicio de plataforma" })).toBeVisible();
}

for (const scheme of ["light", "dark"] as const) {
  test.describe(`consola (${scheme})`, () => {
    test.use({ colorScheme: scheme });

    test(`login con MFA y pantallas principales (${scheme})`, async ({ page }) => {
      await page.goto("/nt-admin/login/");
      await expect(page.getByText("Código MFA (6 dígitos)")).toBeVisible();
      await page.screenshot({ path: `${EVIDENCE}/consola-login-${scheme}.png` });
      await loginStaff(page, "superadmin@nautilustech.test");
      await page.screenshot({ path: `${EVIDENCE}/consola-inicio-${scheme}.png` });
      await page.goto("/nt-admin/tenancy/tenant/");
      await expect(page.getByText("Transportes Ejemplo S.A.S.")).toBeVisible();
      await page.screenshot({ path: `${EVIDENCE}/consola-empresas-${scheme}.png` });
    });
  });
}

test("formulario de alta de empresa con ayudas", async ({ page }) => {
  await loginStaff(page, "superadmin@nautilustech.test");
  await page.goto("/nt-admin/tenancy/tenant/add/");
  await expect(page.getByText("Correo del Dueño")).toBeVisible();
  const help = page.locator(".ff-help").first();
  await help.click();
  await expect(page.locator(".ff-tooltip")).toBeVisible();
  await page.screenshot({ path: `${EVIDENCE}/consola-crear-empresa.png`, fullPage: true });
});

test("suscripción: motivo obligatorio y confirmación de suspensión", async ({ page }) => {
  await loginStaff(page, "superadmin@nautilustech.test");
  await page.goto("/nt-admin/licensing/subscription/");
  await page.getByRole("link", { name: "Transportes Ejemplo S.A.S." }).first().click();
  await expect(page.getByText("Motivo del cambio")).toBeVisible();
  await page.screenshot({ path: `${EVIDENCE}/consola-suscripcion.png`, fullPage: true });
  await page.goto("/nt-admin/licensing/subscription/");
  await page.locator("input.action-select").first().check();
  await page.selectOption("select[name=action]", "suspend_selected");
  await page.locator("button[name=index], button[type=submit]").filter({ hasText: /Ir|Go|Ejecutar/ }).first().click();
  await expect(page.getByText("No se elimina ningún dato.")).toBeVisible();
  await page.screenshot({ path: `${EVIDENCE}/consola-confirmar-suspension.png` });
});

test("auditoría de accesos", async ({ page }) => {
  await loginStaff(page, "superadmin@nautilustech.test");
  await page.goto("/nt-admin/audit/auditevent/");
  await expect(page.getByText("Inicio de sesión").first()).toBeVisible();
  await page.screenshot({ path: `${EVIDENCE}/consola-auditoria.png` });
});

test("soporte de solo lectura no puede crear empresas", async ({ page }) => {
  await loginStaff(page, "soporte@nautilustech.test");
  const resp = await page.goto("/nt-admin/tenancy/tenant/add/");
  expect(resp?.status()).toBe(403);
});

test("un usuario de empresa no entra a la consola", async ({ page }) => {
  const c = cred("dueno@transportes-ejemplo.test");
  await page.goto("/nt-admin/login/");
  await page.fill("#id_username", c.email);
  await page.fill("#id_password", c.password);
  await page.fill("#id_otp_token", await freshTotp(c.otpauth!));
  await page.click("button[type=submit]");
  await expect(page.getByText("Correo, contraseña o código no válidos.")).toBeVisible();
});
