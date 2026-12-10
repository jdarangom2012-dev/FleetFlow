import { render, screen } from "@testing-library/react-native";

import { openNodeDb } from "../../db/nodeDb";
import { ThemeProvider } from "../../ui/theme";
import { upsertServiceFromServer } from "./repository";
import { ServiceDetail, ServicesList } from "./screens";

const wrap = (el: React.ReactElement) => render(<ThemeProvider>{el}</ThemeProvider>);
const NOW = new Date("2026-12-10T20:00:00Z"); // 10-dic, 3:00 p. m. en Colombia
const svc = (id: string, start: string) => ({
  id, reference: "R", customer: `Cliente ${id}`, scheduled_start: start, scheduled_end: start.replace("T12", "T14"),
  passengers_count: 3, notes: "", status: "ASIGNADO", version: 1, vehicle: { id: "v1", plate: "ABC123", odometer_km: 1 }, odometer_start: null,
  stops: [{ id: `${id}-a`, sequence: 1, kind: "RECOGIDA", address: "Aeropuerto JMC", status: "PENDIENTE" }],
});

test("Mis servicios muestra Hoy y Próximos con el día de la semana", async () => {
  const db = openNodeDb();
  upsertServiceFromServer(db, svc("hoy", "2026-12-10T22:00:00Z"));
  upsertServiceFromServer(db, svc("quince", "2026-12-15T12:00:00Z"));
  await wrap(<ServicesList db={db} onOpen={() => {}} now={NOW} />);
  expect(screen.getByText("Hoy (1)")).toBeTruthy();
  expect(screen.getByText("Próximos (1)")).toBeTruthy();
  expect(screen.getByText(/mar.*15\/12.*Cliente quince/)).toBeTruthy();
});

test("un servicio del día 15 se ve el 10, pero no se puede iniciar todavía", async () => {
  const db = openNodeDb();
  upsertServiceFromServer(db, svc("quince", "2026-12-15T12:00:00Z"));
  await wrap(<ServiceDetail db={db} id="quince" newId={() => "x"} onBack={() => {}} onInspect={() => {}} onChanged={() => {}} now={NOW} />);
  expect(screen.getByTestId("scheduled-later")).toBeTruthy();
  expect(screen.queryByTestId("advance")).toBeNull();
  expect(screen.queryByTestId("go-inspection")).toBeNull();
});

test("el mismo día del servicio aparece la inspección para salir", async () => {
  const db = openNodeDb();
  upsertServiceFromServer(db, svc("quince", "2026-12-15T12:00:00Z"));
  await wrap(<ServiceDetail db={db} id="quince" newId={() => "x"} onBack={() => {}} onInspect={() => {}} onChanged={() => {}} now={new Date("2026-12-15T11:00:00Z")} />);
  expect(screen.queryByTestId("scheduled-later")).toBeNull();
  expect(screen.getByTestId("go-inspection")).toBeTruthy();
});
