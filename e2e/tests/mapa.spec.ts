import { spawn, spawnSync } from "node:child_process";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { EVIDENCE, cred, freshTotp } from "./helpers";

// Sprint 07: mapa, tiempo real, historial, geocercas y alertas. Usa `simular_gps` (posiciones ficticias).
const OUT = EVIDENCE.replace("sprint-01", "sprint-07");
const BACKEND = path.resolve(__dirname, "../../backend");
const PY = path.join(BACKEND, ".venv/Scripts/python.exe");

async function login(page: Page, email: string) {
  const c = cred(email);
  await page.goto("/app/ingresar/");
  await page.fill("#id_email", c.email);
  await page.fill("#id_password", c.password);
  await page.getByRole("button", { name: "Ingresar" }).click();
  await page.fill("#id_code", await freshTotp(c.otpauth!));
  await page.getByRole("button", { name: "Verificar" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
}

function watch(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(`${e.stack} @ ${page.url()}`));
  return errors;
}

test.beforeAll(() => {
  const r = spawnSync(PY, ["manage.py", "simular_gps"], { cwd: BACKEND, encoding: "utf-8" });
  expect(r.status, r.stderr).toBe(0);
});

for (const scheme of ["light", "dark"] as const) {
  test.describe(scheme, () => {
    test.use({ colorScheme: scheme });
    test(`mapa en vivo (${scheme})`, async ({ page }) => {
      const errors = watch(page);
      await login(page, "dueno@transportes-ejemplo.test");
      await page.goto("/app/mapa/");
      await expect(page.locator("#live-status")).toContainText("En vivo");
      await expect(page.locator(".ff-marker", { hasText: "SIM" })).toHaveCount(3);
      const list = page.locator("#vehicle-list");
      await expect(list.locator("li", { hasText: "SIM103" })).toContainText("Sin señal");
      await page.waitForTimeout(2500);
      await page.screenshot({ path: `${OUT}/panel-mapa-${scheme}.png` });
      await list.getByRole("button", { name: /SIM101/ }).click();
      await expect(page.locator(".ff-popup")).toContainText("Conductor Simulado 1");
      await page.waitForTimeout(1500);
      await page.screenshot({ path: `${OUT}/panel-mapa-vehiculo-${scheme}.png` });
      expect(errors).toEqual([]);
    });
  });
}

test("una posición nueva mueve el vehículo sin recargar la página", async ({ page }) => {
  await login(page, "dueno@transportes-ejemplo.test");
  await page.goto("/app/mapa/");
  await expect(page.locator("#live-status")).toContainText("En vivo");
  const item = page.locator("#vehicle-list li", { hasText: "SIM101" });
  const polls: string[] = [];
  page.on("request", (r) => r.url().includes("/mapa/posiciones/") && polls.push(r.url()));
  const before = await item.innerText();
  const sim = spawn(PY, ["manage.py", "simular_gps", "--segundos", "12"], { cwd: BACKEND });
  await expect.poll(() => item.innerText(), { timeout: 40_000 }).not.toBe(before);
  await new Promise((r) => sim.on("close", r));
  expect(polls).toEqual([]); // llegó por WebSocket, no por sondeo
});

test("si el tiempo real se cae, sigue actualizando por sondeo", async ({ page }) => {
  await page.routeWebSocket(/\/ws\/fleet/, (ws) => ws.close());
  await login(page, "dueno@transportes-ejemplo.test");
  const poll = page.waitForResponse((r) => r.url().includes("/mapa/posiciones/"));
  await page.goto("/app/mapa/");
  expect((await poll).status()).toBe(200);
  await expect(page.locator("#live-status")).toContainText("Reconectando");
});

test("historial, geocercas y alertas", async ({ page }) => {
  const errors = watch(page);
  await login(page, "dueno@transportes-ejemplo.test");
  await page.goto("/app/mapa/historial/");
  await page.selectOption("#h-v", { label: "SIM101" });
  await page.getByRole("button", { name: "Ver recorrido" }).click();
  await expect(page.getByText("Distancia GPS")).toBeVisible();
  await expect(page.locator(".ff-marker", { hasText: "Inicio" }).first()).toBeVisible();
  await page.waitForTimeout(2500);
  await page.screenshot({ path: `${OUT}/panel-historial.png`, fullPage: true });

  await page.goto("/app/geocercas/");
  await expect(page.getByText("Terminal Ficticia")).toBeVisible();
  const box = (await page.locator("#map").boundingBox())!;
  await page.waitForTimeout(1500);
  await page.mouse.click(box.x + box.width / 3, box.y + box.height / 3);
  await expect(page.locator("#id_latitude")).not.toHaveValue("");
  const name = `Zona Demo ${Date.now() % 100000}`;
  await page.fill("#id_name", name);
  await page.screenshot({ path: `${OUT}/panel-geocercas.png`, fullPage: true });
  await page.getByRole("button", { name: "Crear geocerca" }).click();
  await expect(page.locator("strong").filter({ hasText: name })).toBeVisible();
  await page.getByRole("button", { name: `Desactivar ${name}` }).click();
  await expect(page.getByRole("button", { name: `Activar ${name}` })).toBeVisible();
  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: `Eliminar ${name}` }).click();
  await expect(page.locator("strong").filter({ hasText: name })).toHaveCount(0);

  await page.goto("/app/mapa/alertas/");
  await expect(page.getByRole("cell", { name: "SIM101" }).first()).toBeVisible();
  await page.screenshot({ path: `${OUT}/panel-alertas.png`, fullPage: true });
  expect(errors).toEqual([]);
});

test("plan Esencial no abre el mapa", async ({ page }) => {
  await login(page, "dueno@rutas-demo.test");
  const r = await page.goto("/app/mapa/");
  expect(await page.locator("#map").count()).toBe(0);
  expect(r!.status()).toBeLessThan(500);
  await page.screenshot({ path: `${OUT}/panel-mapa-esencial.png` });
});

test("mapa en celular sin desbordar", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, "dueno@transportes-ejemplo.test");
  await page.goto("/app/mapa/");
  await expect(page.locator("#live-status")).toContainText("En vivo");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  await page.waitForTimeout(2000);
  await page.screenshot({ path: `${OUT}/panel-mapa-movil.png` });
});
