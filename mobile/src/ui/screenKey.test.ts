import { screenKey } from "./screenKey";

test("una sincronización no borra lo que se está escribiendo (odómetro, gasto, novedad, inspección)", () => {
  for (const t of ["service", "new-expense", "new-incident", "inspection"]) expect(screenKey(t, 1, "a")).toBe(screenKey(t, 2, "a"));
  expect(screenKey("service", 1, "a")).not.toBe(screenKey("service", 1, "b"));
  expect(screenKey("services", 1, null)).not.toBe(screenKey("services", 2, null)); // las listas sí se refrescan
});
