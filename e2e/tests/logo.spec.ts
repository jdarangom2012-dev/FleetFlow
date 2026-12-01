import { expect, test } from "@playwright/test";

// El logo correcto según el tema: antes, en automático oscuro, se mostraba el de fondo claro y no se leía.
for (const [system, cookie, file] of [
  ["dark", "", "oscuro"],
  ["light", "", "claro"],
  ["dark", "light", "claro"],
  ["light", "dark", "oscuro"],
] as const) {
  test(`logo con sistema ${system} y preferencia ${cookie || "automática"}`, async ({ browser }) => {
    const ctx = await browser.newContext({ colorScheme: system });
    const page = await ctx.newPage();
    if (cookie) await ctx.addCookies([{ name: "ff_theme", value: cookie, url: "http://127.0.0.1:8010" }]);
    await page.goto("/app/ingresar/");
    const visible = page.locator("img[alt='FleetFlow AI']:visible");
    await expect(visible).toHaveCount(1);
    expect(await visible.getAttribute("src")).toContain(`horizontal-${file}`);
    await ctx.close();
  });
}
