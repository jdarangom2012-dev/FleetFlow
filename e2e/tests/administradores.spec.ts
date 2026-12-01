import { expect, test } from "@playwright/test";
import { EVIDENCE, cred, freshTotp } from "./helpers";

// El superadministrador asocia administradores de una empresa desde la consola.
const OUT = EVIDENCE.replace("sprint-01", "sprint-09");

test("asociar un administrador desde la ficha de la empresa", async ({ page, browser }) => {
  const c = cred("superadmin@nautilustech.test");
  await page.goto("/nt-admin/login/");
  await page.fill("#id_username", c.email);
  await page.fill("#id_password", c.password);
  await page.fill("#id_otp_token", await freshTotp(c.otpauth!));
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await page.goto("/nt-admin/tenancy/tenant/");
  await page.getByRole("link", { name: "Transportes Ejemplo S.A.S." }).first().click();
  await expect(page.getByText("dueno@transportes-ejemplo.test")).toBeVisible();
  await page.screenshot({ path: `${OUT}/consola-empresa-administradores.png`, fullPage: true });
  await page.getByRole("link", { name: "Asociar administrador" }).click();
  await expect(page.locator("#id_tenant")).not.toHaveValue(""); // llega con la empresa elegida
  const email = `admin${Date.now() % 1000000}@transportes-ejemplo.test`;
  await page.fill("#id_email", email);
  await page.selectOption("#id_role", "ADMIN");
  await page.screenshot({ path: `${OUT}/consola-asociar-administrador.png`, fullPage: true });
  await page.locator("[name='_save']").first().click();
  const link = page.getByRole("link", { name: "enlace de activación" });
  await expect(link).toBeVisible();
  const ctx = await browser.newContext();
  const guest = await ctx.newPage();
  await guest.goto((await link.getAttribute("href"))!);
  await expect(guest.getByText("Te invitaron a Transportes Ejemplo S.A.S.")).toBeVisible();
  await expect(guest.getByText(email)).toBeVisible();
  await ctx.close(); // no se activa: la invitación queda pendiente
});
