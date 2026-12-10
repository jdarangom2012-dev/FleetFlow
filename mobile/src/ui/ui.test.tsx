import { fireEvent, render, screen } from "@testing-library/react-native";

import { openNodeDb } from "../db/nodeDb";
import { LoginScreen, NewPasswordScreen } from "../features/auth/screens";
import { MoreScreen } from "../features/home/screens";
import { IncidentForm } from "../features/incidents/IncidentForm";
import { listIncidents } from "../features/incidents/repository";
import { SyncCenter } from "../features/sync/SyncCenter";
import type { SyncStatus } from "../sync/engine";
import { pendingCount } from "../sync/outbox";
import { HelpButton } from "./components";
import { SyncBar, syncLabel } from "./SyncBar";
import { ThemeProvider } from "./theme";

const base: SyncStatus = { phase: "idle", pending: 0, sentInRun: 0, totalInRun: 0, held: 0, review: 0, lastSyncAt: null, message: null, nextRetryAt: null };
const wrap = (ui: React.ReactElement, mode: "light" | "dark" = "light") => render(<ThemeProvider initialMode={mode}>{ui}</ThemeProvider>);

test.each([
  [{ phase: "offline", pending: 12 }, "⚠ Sin conexión · 12 pendientes"],
  [{ phase: "syncing", sentInRun: 8, totalInRun: 12 }, "⟳ Sincronizando 8/12"],
  [{ phase: "synced", lastSyncAt: "2026-11-29T15:35:00Z" }, "✓ Sincronizado 10:35"],
  [{ phase: "synced", held: 3 }, "⏸ 3 retenidos en el servidor"],
  [{ phase: "offline", pending: 1 }, "⚠ Sin conexión · 1 pendiente"],
  [{ phase: "synced", review: 1 }, "⚠ 1 para revisión · toca para ver"],
  [{ phase: "stopped" }, "⛔ Sincronización detenida · toca para ver"],
] as const)("indicador de sincronización %j", (partial, text) => {
  expect(syncLabel({ ...base, ...partial } as SyncStatus).text).toBe(text);
});

test("la barra abre el centro de sincronización y anuncia su estado", async () => {
  const onPress = jest.fn();
  await wrap(<SyncBar status={{ ...base, phase: "offline", pending: 2 }} onPress={onPress} />);
  const bar = screen.getByTestId("sync-bar");
  expect(bar.props.accessibilityLabel).toContain("Sin conexión · 2 pendientes");
  await fireEvent.press(bar);
  expect(onPress).toHaveBeenCalled();
});

test("la ayuda '?' abre una hoja accesible y se cierra", async () => {
  await wrap(<HelpButton title="Galones" text="Cantidad que aparece en el recibo." />);
  expect(screen.queryByText("Cantidad que aparece en el recibo.")).toBeNull();
  await fireEvent.press(screen.getByLabelText("Ayuda: Galones"));
  expect(screen.getByText("Cantidad que aparece en el recibo.")).toBeTruthy();
  await fireEvent.press(screen.getByText("Entendido"));
  expect(screen.queryByText("Cantidad que aparece en el recibo.")).toBeNull();
});

test("formulario de novedad: valida y guarda en SQLite + outbox sin red", async () => {
  const db = openNodeDb();
  let id = 0;
  const onSaved = jest.fn();
  await wrap(<IncidentForm db={db} newId={() => `id-${++id}`} onSaved={onSaved} onCancel={jest.fn()} />, "dark");
  await fireEvent.press(screen.getByTestId("incident-save"));
  expect(screen.getByText("Error: Elige el tipo de novedad.")).toBeTruthy();
  expect(onSaved).not.toHaveBeenCalled();
  await fireEvent.press(screen.getByRole("radio", { name: "Falla mecánica" }));
  await fireEvent.changeText(screen.getByTestId("incident-description"), "Llanta pinchada en la autopista Norte");
  await fireEvent.press(screen.getByTestId("incident-save"));
  expect(onSaved).toHaveBeenCalled();
  expect(listIncidents(db)[0].local_state).toBe("pending");
  expect(pendingCount(db)).toBe(1);
});

test("centro de sincronización muestra lo que requiere revisión sin borrar la copia local", async () => {
  await wrap(
    <SyncCenter
      status={{ ...base, phase: "synced", review: 1 }}
      review={[
        {
          event_id: "e1",
          seq: 1,
          entity: "incident",
          entity_id: "i1",
          operation: "update",
          base_version: 1,
          schema_version: 1,
          occurred_at: "2026-11-29T15:00:00Z",
          payload: "{}",
          status: "conflict",
          attempts: 1,
          next_attempt_at: null,
          last_error: "Otra persona o dispositivo cambió este registro.",
          result: null,
          created_at: "2026-11-29T15:00:00Z",
        },
      ]}
      onSyncNow={jest.fn()}
    />,
  );
  expect(screen.getByText("⚠ Conflicto: alguien más cambió este registro")).toBeTruthy();
  expect(screen.getByText(/Tu copia se conserva/)).toBeTruthy();
});

test("login sin registro público y contraseña con mostrar/ocultar", async () => {
  const onSubmit = jest.fn();
  await wrap(<LoginScreen onSubmit={onSubmit} />);
  expect(screen.getByText(/No existe registro público/)).toBeTruthy();
  expect(screen.queryByText(/Crear cuenta/i)).toBeNull();
  await fireEvent.changeText(screen.getByTestId("login-email"), " conductor@empresa-ficticia.test ");
  await fireEvent.changeText(screen.getByTestId("login-password"), "Clave-de-prueba-1");
  expect(screen.getByTestId("login-password").props.secureTextEntry).toBe(true);
  await fireEvent.press(screen.getByText("Mostrar contraseña"));
  expect(screen.getByTestId("login-password").props.secureTextEntry).toBe(false);
  await fireEvent.press(screen.getByTestId("login-submit"));
  expect(onSubmit).toHaveBeenCalledWith("conductor@empresa-ficticia.test", "Clave-de-prueba-1");
});

test("primer ingreso: crea su contraseña en la app (mínimo 12 y repetida)", async () => {
  const onSubmit = jest.fn();
  const onCancel = jest.fn();
  await wrap(<NewPasswordScreen onSubmit={onSubmit} onCancel={onCancel} />);
  expect(screen.getByText("Crea tu contraseña")).toBeTruthy();
  await fireEvent.changeText(screen.getByTestId("new-password"), "corta");
  expect(screen.getByText(/Mínimo 12 caracteres/)).toBeTruthy();
  await fireEvent.press(screen.getByTestId("new-password-submit"));
  expect(onSubmit).not.toHaveBeenCalled();
  await fireEvent.changeText(screen.getByTestId("new-password"), "mi-bus-azul-de-buga");
  await fireEvent.changeText(screen.getByTestId("new-password-again"), "mi-bus-azul-de-bug");
  expect(screen.getByText(/No coinciden/)).toBeTruthy();
  await fireEvent.changeText(screen.getByTestId("new-password-again"), "mi-bus-azul-de-buga");
  await fireEvent.press(screen.getByTestId("new-password-submit"));
  expect(onSubmit).toHaveBeenCalledWith("mi-bus-azul-de-buga");
  await fireEvent.press(screen.getByText("Volver"));
  expect(onCancel).toHaveBeenCalled();
});

test("cambio de tema claro/oscuro/automático", async () => {
  const onMode = jest.fn();
  await wrap(<MoreScreen mode="auto" onMode={onMode} onLogout={jest.fn()} email="x@empresa-ficticia.test" />);
  expect(screen.getByText("✓ Automático")).toBeTruthy();
  await fireEvent.press(screen.getByText("Oscuro"));
  expect(onMode).toHaveBeenCalledWith("dark");
});
