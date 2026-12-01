import { fireEvent, render, screen } from "@testing-library/react-native";

import { ApiError, type PhotoUpload, type PushEvent, type PushResult, type SyncApi } from "../../api/types";
import { openNodeDb } from "../../db/nodeDb";
import { getState, MIGRATIONS, migrate, setState } from "../../db/schema";
import { SyncEngine } from "../../sync/engine";
import { ThemeProvider } from "../../ui/theme";
import { IncidentForm } from "../incidents/IncidentForm";
import { IncidentList } from "../incidents/IncidentList";
import { addPhoto, createIncident, listIncidents, MAX_PHOTOS, pendingPhotos, photosToUpload } from "../incidents/repository";
import { upsertServiceFromServer } from "../services/repository";
import { daysLeft, docState, emergencyContact, listDocuments, removeDocument, upsertDocumentFromServer } from "./repository";
import { DocumentsScreen, EmergencyCard } from "./screens";

let n = 0;
const ids = { newId: () => `00000000-0000-4000-c000-${String(++n).padStart(12, "0")}` };
const NOW = new Date("2026-12-01T15:00:00Z");
const photo = { localUri: "file:///x.jpg", sha256: "a".repeat(64), mime: "image/jpeg" };
const wrap = (el: React.ReactElement) => render(<ThemeProvider>{el}</ThemeProvider>);

const service = (status = "EN_CAMINO", docs: { label: string; expires_at: string }[] = []) => ({
  id: "svc-1", reference: "R", customer: "Cliente Ficticio", scheduled_start: "2026-12-01T14:00:00Z", scheduled_end: "2026-12-01T16:00:00Z",
  passengers_count: 1, notes: "", status, version: 1, vehicle: { id: "v1", plate: "ABC123", odometer_km: 1, documents: docs }, odometer_start: 0, stops: [],
});

function api(over: Partial<SyncApi> = {}): SyncApi {
  return {
    push: async (_d: string, _n: number, evs: PushEvent[]): Promise<PushResult[]> => evs.map((e) => ({ event_id: e.event_id, status: "acked" }) as PushResult),
    results: async () => [],
    pull: async () => ({ changes: [], cursor: "1", has_more: false, entitlements: null }),
    bootstrap: async () => ({ records: [], next: null, cursor: "0", entitlements: null }),
    ...over,
  };
}
const engine = (db: ReturnType<typeof openNodeDb>, a: SyncApi) => new SyncEngine({ db, api: a, deviceId: "d", isOnline: () => true });

test("vencimiento con el calendario de Colombia, no el del teléfono", () => {
  expect(daysLeft("2026-12-01", new Date("2026-12-02T03:00:00Z"))).toBe(0); // 10 p. m. del 1 en Colombia
  expect(daysLeft("2026-12-01", new Date("2026-12-02T06:00:00Z"))).toBe(-1);
  expect(docState("2026-11-30", NOW, 30)).toEqual({ level: "expired", text: "Vencido hace 1 día" });
  expect(docState("2026-12-01", NOW, 30)).toEqual({ level: "soon", text: "Vence hoy" });
  expect(docState("2026-12-31", NOW, 30).level).toBe("soon");
  expect(docState("2027-01-01", NOW, 30).level).toBe("ok");
});

test("muestra los propios y los del vehículo con servicio pendiente, el más urgente primero", () => {
  const db = openNodeDb();
  upsertDocumentFromServer(db, { id: "d1", label: "Licencia", number: "", expires_at: "2027-01-01" });
  upsertServiceFromServer(db, service("ASIGNADO", [{ label: "SOAT", expires_at: "2026-12-05" }]));
  expect(listDocuments(db).map((d) => [d.owner, d.label])).toEqual([["ABC123", "SOAT"], ["Tuyo", "Licencia"]]);
  upsertServiceFromServer(db, { ...service("FINALIZADO", [{ label: "SOAT", expires_at: "2026-12-05" }]), version: 2 });
  removeDocument(db, "d1");
  expect(listDocuments(db)).toEqual([]);
});

test("servicios guardados antes de esta versión no rompen la pantalla", () => {
  const db = openNodeDb();
  const old = service("ASIGNADO");
  upsertServiceFromServer(db, { ...old, vehicle: { id: "v1", plate: "ABC123", odometer_km: 1 } });
  expect(listDocuments(db)).toEqual([]);
});

test("al actualizar la app se vuelve a descargar todo, sin tocar los pendientes", () => {
  const db = openNodeDb();
  createIncident(db, { type: "VIA", severity: "BAJA", description: "Derrumbe" }, ids);
  setState(db, "cursor", "99");
  db.exec("DROP TABLE documents; DROP TABLE incident_photos; ALTER TABLE incidents DROP COLUMN service_id");
  db.exec("DROP TABLE ai_drafts");
  db.run("UPDATE schema_version SET version = ?", [MIGRATIONS.findIndex((m) => m.includes("CREATE TABLE documents"))]);
  migrate(db);
  expect(getState(db, "cursor")).toBeUndefined();
  expect(db.get<{ n: number }>("SELECT COUNT(*) AS n FROM outbox")!.n).toBe(1);
});

test("la novedad queda vinculada al servicio en curso", () => {
  const db = openNodeDb();
  upsertServiceFromServer(db, service());
  const i = createIncident(db, { type: "VIA", severity: "BAJA", description: "Derrumbe" }, ids);
  expect(i.service_id).toBe("svc-1");
  const ev = db.get<{ payload: string }>("SELECT payload FROM outbox")!;
  expect(JSON.parse(ev.payload).service_id).toBe("svc-1");
});

test("foto sin conexión: espera a que la novedad llegue y después se sube", async () => {
  const db = openNodeDb();
  const i = createIncident(db, { type: "ACCIDENTE", severity: "ALTA", description: "Golpe leve" }, ids);
  addPhoto(db, i.id, photo, ids);
  expect(photosToUpload(db, NOW)).toHaveLength(0);
  expect(pendingPhotos(db)).toBe(1);
  const sent: PhotoUpload[] = [];
  await engine(db, api({ uploadPhoto: async (p) => void sent.push(p) })).sync();
  expect(sent).toHaveLength(1);
  expect(sent[0]).toMatchObject({ incident_id: i.id, sha256: photo.sha256 });
  expect(pendingPhotos(db)).toBe(0);
});

test("foto: red caída se reintenta, archivo inválido queda para revisión y no frena lo demás", async () => {
  const db = openNodeDb();
  const i = createIncident(db, { type: "ACCIDENTE", severity: "ALTA", description: "Golpe leve" }, ids);
  addPhoto(db, i.id, photo, ids);
  await engine(db, api({ uploadPhoto: async () => { throw new ApiError(500, "error", "Falla"); } })).sync();
  expect(pendingPhotos(db)).toBe(1);
  const st = await engine(db, api({ uploadPhoto: async () => { throw new ApiError(415, "unsupported_file", "Solo fotos"); } })).syncNow();
  expect(db.get<{ status: string }>("SELECT status FROM incident_photos")!.status).toBe("failed");
  expect(pendingPhotos(db)).toBe(0);
  expect(st?.phase ?? "synced").toBe("synced");
});

test("máximo cinco fotos", () => {
  const db = openNodeDb();
  const i = createIncident(db, { type: "VIA", severity: "BAJA", description: "Derrumbe" }, ids);
  for (let k = 0; k < MAX_PHOTOS; k++) addPhoto(db, i.id, photo, ids);
  expect(() => addPhoto(db, i.id, photo, ids)).toThrow();
});

test("formulario: guarda la novedad con su foto", async () => {
  const db = openNodeDb();
  const saved = jest.fn();
  await wrap(<IncidentForm db={db} newId={ids.newId} capture={async () => photo} onSaved={saved} onCancel={() => undefined} />);
  await fireEvent.press(screen.getByText("Falla mecánica"));
  await fireEvent.changeText(screen.getByTestId("incident-description"), "Ruido en el freno");
  await fireEvent.press(screen.getByText("Tomar foto"));
  expect(await screen.findByText(/1 foto/)).toBeTruthy();
  await fireEvent.press(screen.getByText("Guardar novedad"));
  expect(saved).toHaveBeenCalled();
  expect(listIncidents(db)[0].photos).toBe(1);
});

test("la lista muestra el estado de gestión que puso la empresa", async () => {
  const db = openNodeDb();
  createIncident(db, { type: "VIA", severity: "BAJA", description: "Derrumbe" }, ids);
  db.run("UPDATE incidents SET status = 'CERRADA', local_state = 'synced'");
  await wrap(<IncidentList items={listIncidents(db)} onNew={() => undefined} />);
  expect(screen.getByText(/Cerrada/)).toBeTruthy();
});

test("emergencia: 123 siempre; el contacto solo si es un teléfono válido", async () => {
  const db = openNodeDb();
  setState(db, "entitlements", JSON.stringify({ emergency: { name: "Coordinación", phone: "+57 300 000 0000" } }));
  const open = jest.fn();
  await wrap(<EmergencyCard contact={emergencyContact(db)} open={open} />);
  await fireEvent.press(screen.getByText("Llamar al 123"));
  await fireEvent.press(screen.getByText("Llamar a Coordinación"));
  expect(open.mock.calls).toEqual([["tel:123"], ["tel:+573000000000"]]);
  setState(db, "entitlements", JSON.stringify({ emergency: { name: "x", phone: "300;ext=1" } }));
  expect(emergencyContact(db)).toBeNull();
});

test("pantalla de documentos avisa sin afirmar validez legal", async () => {
  await wrap(<DocumentsScreen items={[{ key: "1", owner: "ABC123", label: "SOAT", expires_at: "2026-11-30" }]} maxDays={30} now={NOW} onBack={() => undefined} />);
  expect(screen.getByText(/Vencido hace 1 día · 30\/11\/2026/)).toBeTruthy();
  expect(screen.getByText(/No certifican la vigencia legal/)).toBeTruthy();
});
