import { expect, test } from "@playwright/test";
import { cred, freshTotp } from "./helpers";

// Solo el superadministrador nombra Dueños y Administradores.
test("la empresa no puede elegir Dueño ni Administrador al invitar", async ({ page }) => {
  const c = cred("dueno@rutas-demo.test");
  await page.goto("/app/ingresar/");
  await page.fill("#id_email", c.email);
  await page.fill("#id_password", c.password);
  await page.getByRole("button", { name: "Ingresar" }).click();
  await page.fill("#id_code", await freshTotp(c.otpauth!));
  await page.getByRole("button", { name: "Verificar" }).click();
  await page.goto("/app/usuarios/");
  const form = page.locator("section", { hasText: "Invitar persona" }).last();
  for (const r of ["DRIVER", "DISPATCHER", "FINANCE", "AUDITOR"]) await expect(form.locator(`input[value='${r}']`)).toHaveCount(1);
  for (const r of ["OWNER", "ADMIN"]) await expect(form.locator(`input[value='${r}']`)).toHaveCount(0);
  await expect(page.getByText("los nombra NautilusTech")).toBeVisible();
});

test("la consola ofrece suspender el acceso, con motivo", async ({ page }) => {
  const c = cred("superadmin@nautilustech.test");
  await page.goto("/nt-admin/login/");
  await page.fill("#id_username", c.email);
  await page.fill("#id_password", c.password);
  await page.fill("#id_otp_token", await freshTotp(c.otpauth!));
  await page.getByRole("button", { name: "Iniciar sesión" }).click();
  await page.goto("/nt-admin/tenancy/tenant/");
  await page.getByRole("link", { name: "Rutas Demo Ltda." }).first().click();
  await page.getByRole("link", { name: "Usuario y contraseña" }).first().click();
  await page.locator("#st-reason").fill("Prueba automática");
  await page.getByRole("button", { name: "Suspender acceso" }).click();
  await expect(page.getByText("acceso suspendido")).toBeVisible();
  await page.getByRole("link", { name: "Usuario y contraseña" }).first().click();
  await page.locator("#st-reason").fill("Prueba automática");
  await page.getByRole("button", { name: "Reactivar acceso" }).click();
  await expect(page.getByText("acceso reactivado")).toBeVisible();
});
