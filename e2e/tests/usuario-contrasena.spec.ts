import { expect, test } from "@playwright/test";
import { EVIDENCE, cred, freshTotp } from "./helpers";

// El superadministrador crea un administrador con usuario y contraseña temporal; la persona entra y la cambia.
const OUT = EVIDENCE.replace("sprint-01", "sprint-09");

test("asignar usuario y contraseña, entrar con el usuario y cambiarla", async ({ page, browser }) => {
  const c = cred("superadmin@nautilustech.test");
  const n = Date.now() % 10000000;
  const temp = `Temporal-${n}-Segura!`;
  await page.goto("/nt-admin/login/");
  await page.fill("#id_username", c.email);
  await page.fill("#id_password", c.password);
  await page.fill("#id_otp_token", await freshTotp(c.otpauth!));
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await page.goto("/nt-admin/accounts/invitation/add/");
  await page.selectOption("#id_tenant", { label: "Transportes Ejemplo S.A.S." });
  await page.fill("#id_email", `e2e${n}@transportes-ejemplo.test`);
  await page.selectOption("#id_role", "ADMIN");
  await page.fill("#id_full_name", "Administrador Ficticio");
  await page.fill("#id_username", `e2e.${n}`);
  await page.fill("#id_temp_password", temp);
  await page.screenshot({ path: `${OUT}/consola-asociar-administrador.png`, fullPage: true });
  await page.locator("[name='_save']").first().click();
  await expect(page.getByText(`ya puede ingresar en /app/ con e2e.${n}`)).toBeVisible();

  const ctx = await browser.newContext();
  const p = await ctx.newPage();
  await p.goto("/app/ingresar/");
  await p.locator("#id_email").fill(`E2E.${n}`);
  await p.fill("#id_password", temp);
  await p.screenshot({ path: `${OUT}/panel-ingreso-usuario.png` });
  await p.getByRole("button", { name: "Ingresar" }).click();
  await expect(p.getByText("Tu contraseña es temporal")).toBeVisible();
  await p.screenshot({ path: `${OUT}/panel-contrasena-temporal.png` });
  await p.fill("#id_current", temp);
  await p.fill("#id_password", `Propia-${n}-Larga!`);
  await p.fill("#id_password2", `Propia-${n}-Larga!`);
  await p.getByRole("button", { name: "Cambiar contraseña" }).click();
  await expect(p.getByRole("heading", { name: "Dashboard" })).toBeVisible(); // la verificación en dos pasos es opcional
  await ctx.close();
});
