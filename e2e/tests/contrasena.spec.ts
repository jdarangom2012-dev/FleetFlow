import { expect, test } from "@playwright/test";

// "Ver contraseña" en el panel y en la consola.
for (const [name, url] of [["panel", "/app/ingresar/"], ["consola", "/nt-admin/login/"]] as const) {
  test(`ver y ocultar la contraseña (${name})`, async ({ page }) => {
    await page.goto(url);
    const input = page.locator("#id_password");
    await input.fill("texto-de-prueba");
    await page.getByRole("button", { name: "Ver contraseña" }).click();
    await expect(input).toHaveAttribute("type", "text");
    await expect(input).toHaveValue("texto-de-prueba");
    await page.getByRole("button", { name: "Ocultar contraseña" }).click();
    await expect(input).toHaveAttribute("type", "password");
  });
}
