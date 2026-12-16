import { render, screen } from "@testing-library/react-native";

import type { Entitlements } from "../api/types";
import { openNodeDb } from "../db/nodeDb";
import { ThemeProvider } from "../ui/theme";
import { hasModule } from "./entitlements";
import { upsertAdvanceFromServer } from "./expenses/repository";
import { ExpensesScreen } from "./expenses/screens";
import { HomeScreen } from "./home/screens";

const NOW = new Date("2026-12-10T12:00:00Z");
const ent = (over: Partial<Entitlements> = {}): Entitlements => ({
  plan: "PROFESIONAL",
  plan_name: "Profesional",
  modules: ["CORE", "SETTLEMENTS"],
  subscription_status: "ACTIVA",
  licenses: { used: 1, max: 5 },
  received_at: NOW.toISOString(),
  ...over,
});
const later = (h: number) => new Date(NOW.getTime() + h * 3600_000);

test("los módulos del plan valen 72 h; lo básico siempre funciona", () => {
  expect(hasModule(ent(), "SETTLEMENTS", later(71))).toBe(true);
  expect(hasModule(ent(), "SETTLEMENTS", later(73))).toBe(false);
  expect(hasModule(ent(), "SETTLEMENTS", later(-24))).toBe(false); // reloj atrasado
  expect(hasModule(ent(), "GPS", NOW)).toBe(false);
  expect(hasModule(null, "SETTLEMENTS", NOW)).toBe(false);
  expect(hasModule(null, "CORE", later(9999))).toBe(true);
});

const show = (node: React.ReactElement) => render(<ThemeProvider>{node}</ThemeProvider>);

test("Esencial no muestra el saldo de anticipos, pero sí los que ya existían", async () => {
  const db = openNodeDb();
  const esencial = ent({ plan: "ESENCIAL", modules: ["CORE"], received_at: new Date().toISOString() });
  const view = await show(<ExpensesScreen db={db} entitlements={esencial} onNew={() => undefined} />);
  expect(screen.queryByText(/Te queda de la base/)).toBeNull();
  expect(screen.getByText("+ Registrar gasto")).toBeTruthy(); // los gastos están en todos los planes
  await view.unmount();
  upsertAdvanceFromServer(db, { id: "a1", amount_cop: 100000, delivered_at: "2026-12-01T00:00:00Z", status: "ENTREGADO" });
  await show(<ExpensesScreen db={db} entitlements={esencial} onNew={() => undefined} />);
  expect(screen.getByText(/Te queda de la base/)).toBeTruthy();
});

test.each([
  ["VENCIDA", /Suscripción vencida/],
  ["SUSPENDIDA", /Suscripción suspendida/],
] as const)("inicio avisa %s sin perder datos", async (status, text) => {
  await show(<HomeScreen userName="Ana" tenantName="Ficticia" entitlements={ent({ subscription_status: status })} onReport={() => undefined} />);
  expect(screen.getByText(text)).toBeTruthy();
});

test("pago pendiente no molesta al conductor: la operación sigue normal", async () => {
  await show(<HomeScreen userName="Ana" tenantName="Ficticia" entitlements={ent({ subscription_status: "PENDIENTE_PAGO" })} onReport={() => undefined} />);
  expect(screen.queryByText(/Suscripción/)).toBeNull();
});
