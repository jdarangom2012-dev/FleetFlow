import { expect, test, type Page } from "@playwright/test";
import { EVIDENCE, cred, freshTotp } from "./helpers";

// Requiere haber corrido antes `mobile/scripts/evidencias_android_s4.py a` (gasto de combustible con foto desde el emulador).
const OUT = EVIDENCE.replace("sprint-01", "sprint-04");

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

test.describe.configure({ mode: "serial" });

test("gastos: el combustible de la app llega con su foto y se aprueba; el que no tiene foto se rechaza con motivo (Sprint 04)", async ({ page }) => {
  await loginOwner(page);
  await page.getByRole("link", { name: "Gastos", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Gastos/ }).first()).toBeVisible();
  // Se aprueba el que no es duplicado (idempotente: si ya se aprobó en una corrida previa, se omite).
  const conFoto = page
    .locator("article", { hasText: "📎 Comprobante" })
    .filter({ hasNotText: "Posible duplicado" })
    .filter({ has: page.locator("button[value=approve]") });
  if (await conFoto.count()) {
    await conFoto.first().locator("button[value=approve]").click();
    await expect(page.getByText(/Gasto de .*120.000 aprobado/)).toBeVisible(); // la lista muestra pendientes por defecto
  }

  // El segundo combustible igual del mismo día queda marcado como posible duplicado: se rechaza con motivo, nunca se borra.
  // El combustible de los datos demo no tiene foto: también se rechaza con motivo. El conductor ve el motivo en su app.
  for (const [texto, motivo] of [
    ["Posible duplicado", "Registrado dos veces"],
    ["Estación Ficticia Las Palmas", "Falta la foto del recibo"],
  ]) {
    const fila = page.locator("article", { hasText: texto }).filter({ has: page.locator("button[value=reject]") });
    if (await fila.count()) {
      await fila.first().getByPlaceholder("Motivo si rechazas").fill(motivo);
      await fila.first().locator("button[value=reject]").click();
      await expect(page.getByText("Gasto rechazado. El conductor verá el motivo en su app.")).toBeVisible();
    }
  }
  // Vista "Todos": aprobados, rechazados con su motivo, el posible duplicado y la foto subida desde la app.
  await page.goto("/app/gastos/?estado=");
  await expect(page.getByText("Motivo: Registrado dos veces").first()).toBeVisible();
  await expect(page.getByText("📎 Comprobante").first()).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-gastos.png`, fullPage: true });

  // La foto subida desde la app se descarga por el backend y es una imagen JPEG real.
  const fotoHref = await page.getByRole("link", { name: /Comprobante/ }).first().getAttribute("href");
  const foto = await page.request.get(fotoHref!);
  expect(foto.status()).toBe(200);
  expect(foto.headers()["content-type"]).toBe("image/jpeg");

  const almuerzo = page.locator("article", { hasText: "Restaurante Demo" }).locator("button[value=approve]");
  if (await almuerzo.count()) await almuerzo.click();
});

test("anticipos y liquidación con saldo", async ({ page }) => {
  test.setTimeout(240_000); // el inicio de sesión espera un código TOTP nuevo
  await loginOwner(page);
  await page.getByRole("link", { name: "Anticipos" }).click();
  await expect(page.getByRole("heading", { name: "Anticipos", exact: true })).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-anticipos.png`, fullPage: true });

  await page.getByRole("link", { name: "Liquidaciones" }).click();
  await page.locator("#id_driver").selectOption({ label: "Persona Ficticia" });
  await page.getByRole("button", { name: "Ver saldo" }).click();
  await expect(page.getByText(/Gastos aprobados/)).toBeVisible();
  await page.getByRole("button", { name: "Ayuda: Saldo" }).click();
  await page.screenshot({ path: `${OUT}/panel-liquidaciones.png`, fullPage: true });
  await page.keyboard.press("Escape"); // cierra la ayuda abierta, que cubre el botón
  // Idempotente: si la liquidación del periodo ya se preparó en una corrida previa, se abre la existente.
  const existente = page.locator("#contenido a[href*='/app/liquidaciones/']").first();
  if (await existente.count()) await existente.click();
  else await page.getByRole("button", { name: "Preparar liquidación" }).click();
  await expect(page.getByRole("button", { name: "Cerrar liquidación" })).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-liquidacion-detalle.png`, fullPage: true });
});
