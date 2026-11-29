import { expect, test, type Page } from "@playwright/test";
import { EVIDENCE, cred, freshTotp } from "./helpers";

// Sprint 05: modelo comercial. Requiere `datos_demo`. Repetible: no activa descuentos ni registra pagos.
const OUT = EVIDENCE.replace("sprint-01", "sprint-05");

async function loginStaff(page: Page, email: string) {
  const c = cred(email);
  await page.goto("/nt-admin/login/");
  await page.fill("#id_username", c.email);
  await page.fill("#id_password", c.password);
  await page.fill("#id_otp_token", await freshTotp(c.otpauth!));
  await page.click("button[type=submit]");
  await expect(page.getByRole("heading", { name: "Inicio de plataforma" })).toBeVisible();
}

async function loginOwner(page: Page, email: string) {
  const c = cred(email);
  await page.goto("/app/ingresar/");
  await page.fill("#id_email", c.email);
  await page.fill("#id_password", c.password);
  await page.getByRole("button", { name: "Ingresar" }).click();
  await page.fill("#id_code", await freshTotp(c.otpauth!));
  await page.getByRole("button", { name: "Verificar" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
}

test("consola: indicadores, precios, suscripción, descuentos, cobros y cuotas", async ({ page }) => {
  test.setTimeout(240_000);
  await loginStaff(page, "superadmin@nautilustech.test");
  await expect(page.getByText("Ingreso mensual (MRR)").first()).toBeVisible();
  await page.screenshot({ path: `${OUT}/consola-inicio-comercial.png`, fullPage: true });
  await page.goto("/nt-admin/licensing/planprice/");
  await expect(page.getByText("$50.000")).toBeVisible();
  await page.screenshot({ path: `${OUT}/consola-precios.png`, fullPage: true });
  await page.goto("/nt-admin/licensing/subscription/");
  await page.getByRole("link", { name: "Transportes Ejemplo S.A.S." }).click();
  await expect(page.getByText("Motivo del cambio").first()).toBeVisible();
  await page.screenshot({ path: `${OUT}/consola-suscripcion.png`, fullPage: true });
  await page.getByRole("tab", { name: "Precio y cobro" }).click();
  await expect(page.getByText("antes de impuestos").first()).toBeVisible();
  await page.waitForTimeout(800); // transición de la pestaña
  await page.screenshot({ path: `${OUT}/consola-suscripcion-precio.png`, fullPage: true });
  await page.goto("/nt-admin/billing/billingperiod/");
  await expect(page.getByRole("cell", { name: "Pagado", exact: true }).first()).toBeVisible();
  await page.screenshot({ path: `${OUT}/consola-cobros.png`, fullPage: true });
  await page.goto("/nt-admin/billing/payment/add/");
  await page.locator(".ff-help").first().click();
  await expect(page.locator(".ff-tooltip")).toBeVisible();
  await page.screenshot({ path: `${OUT}/consola-registrar-pago.png`, fullPage: true });
  await page.goto("/nt-admin/billing/usagequota/");
  await page.screenshot({ path: `${OUT}/consola-cuotas.png`, fullPage: true });
  await page.goto("/nt-admin/billing/discountrule/");
  await page.locator("input.action-select").first().check();
  await page.locator("select[name=action]").first().selectOption("activate");
  await page.getByRole("button", { name: /^(Ir|Go)$/ }).first().click();
  await expect(page.getByText("Los ya emitidos no cambian")).toBeVisible();
  await page.screenshot({ path: `${OUT}/consola-descuento-impacto.png`, fullPage: true });
});

test("soporte: ve empresas pero no montos ni cobros", async ({ page }) => {
  await loginStaff(page, "soporte@nautilustech.test");
  await expect(page.getByText("Ingreso mensual (MRR)")).toHaveCount(0);
  expect((await page.goto("/nt-admin/billing/payment/"))!.status()).toBe(403);
  await page.goto("/nt-admin/licensing/subscription/");
  await expect(page.getByText("30.000")).toHaveCount(0);
});

test("panel: valor mensual y estado de cuenta del Dueño", async ({ page }) => {
  await loginOwner(page, "dueno@transportes-ejemplo.test");
  await page.goto("/app/suscripcion/");
  await expect(page.getByText("$750.000").first()).toBeVisible(); // 25 × 30.000
  await expect(page.getByText("No es factura electrónica")).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-suscripcion.png`, fullPage: true });
});

test("panel Esencial: función de un plan superior con candado y explicación", async ({ page }) => {
  await loginOwner(page, "dueno@rutas-demo.test");
  await page.getByRole("link", { name: /Anticipos/ }).click();
  await expect(page.getByRole("heading", { name: "No incluido en tu plan" })).toBeVisible();
  await expect(page.getByText("disponible desde el plan Profesional")).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-funcion-no-incluida.png`, fullPage: true });
});
