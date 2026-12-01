import { expect, test } from "@playwright/test";
import { EVIDENCE, cred, freshTotp } from "./helpers";

// Cambio de contraseña: enlace desde la consola. No se cambia la de la cuenta demo: solo se verifica el formulario.
const OUT = EVIDENCE.replace("sprint-01", "sprint-09");

test("la consola envía el enlace y la página rechaza una contraseña débil", async ({ page, browser }) => {
  const c = cred("superadmin@nautilustech.test");
  await page.goto("/nt-admin/login/");
  await page.fill("#id_username", c.email);
  await page.fill("#id_password", c.password);
  await page.fill("#id_otp_token", await freshTotp(c.otpauth!));
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await page.goto("/nt-admin/tenancy/tenant/");
  await page.getByRole("link", { name: "Transportes Ejemplo S.A.S." }).first().click();
  await page.getByRole("listitem").filter({ hasText: "dueno@transportes-ejemplo.test" }).getByRole("link", { name: "Usuario y contraseña" }).click();
  await page.screenshot({ path: `${OUT}/consola-cambiar-contrasena.png`, fullPage: true });
  await page.getByRole("button", { name: "Enviar enlace" }).click();
  const link = page.getByRole("link", { name: "enlace para cambiar la contraseña" });
  await expect(link).toBeVisible();
  const ctx = await browser.newContext();
  const guest = await ctx.newPage();
  await guest.goto((await link.getAttribute("href"))!);
  await expect(guest.getByRole("heading", { name: "Crea tu contraseña" })).toBeVisible();
  await guest.screenshot({ path: `${OUT}/panel-nueva-contrasena.png` });
  await guest.fill("#id_password", "corta");
  await guest.fill("#id_password2", "corta");
  await guest.getByRole("button", { name: "Guardar" }).click();
  await expect(guest.locator("[role=alert]").first()).toBeVisible();
  await ctx.close();
});

test("olvidé mi contraseña responde igual exista o no la cuenta", async ({ page }) => {
  await page.goto("/app/ingresar/");
  await page.getByRole("link", { name: "Olvidé mi contraseña" }).click();
  await page.fill("#id_email", "no-existe@empresa-ficticia.test");
  await page.getByRole("button", { name: "Enviar enlace" }).click();
  await expect(page.getByText("Si la cuenta existe")).toBeVisible();
});
