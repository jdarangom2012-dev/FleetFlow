import type { PushEvent, PushResult, SyncApi } from "../../api/types";
import { openNodeDb } from "../../db/nodeDb";
import { SyncEngine } from "../../sync/engine";
import { countByStatus, pendingCount } from "../../sync/outbox";
import { advance, bogotaDay, getService, groupServices, INSPECTION_ITEMS, isForLaterDay, listServices, recordInspection, StepError, upsertServiceFromServer } from "./repository";

let n = 0;
const ids = { newId: () => `00000000-0000-4000-9000-${String(++n).padStart(12, "0")}` };
const ALL_OK = INSPECTION_ITEMS.map((i) => ({ code: i.code, ok: true }));

const service = (over: Record<string, unknown> = {}) => ({
  id: "svc-1",
  reference: "R-1",
  customer: "Cliente Ficticio",
  scheduled_start: "2026-11-29T15:00:00Z",
  scheduled_end: "2026-11-29T17:00:00Z",
  passengers_count: 4,
  notes: "",
  status: "ASIGNADO",
  version: 3,
  vehicle: { id: "veh-1", plate: "ABC123", odometer_km: 1000 },
  odometer_start: null,
  stops: [
    { id: "s1", sequence: 1, kind: "RECOGIDA", address: "Aeropuerto JMC", status: "PENDIENTE" },
    { id: "s2", sequence: 2, kind: "DESTINO", address: "El Poblado", status: "PENDIENTE" },
  ],
  ...over,
});

test("no se puede salir sin inspección, con hallazgo crítico ni con odómetro menor", () => {
  const db = openNodeDb();
  upsertServiceFromServer(db, service());
  expect(() => advance(db, "svc-1", { odometerKm: 1010 }, ids)).toThrow("inspección");
  const items = ALL_OK.map((i) => (i.code === "FRENOS" ? { ...i, ok: false } : i));
  recordInspection(db, { vehicleId: "veh-1", serviceId: "svc-1", items }, ids);
  expect(() => advance(db, "svc-1", { odometerKm: 1010 }, ids)).toThrow("crítico");
});

test("flujo completo sin conexión: inspección, salida, recogida y cierre quedan en el outbox en orden", () => {
  const db = openNodeDb();
  upsertServiceFromServer(db, service());
  recordInspection(db, { vehicleId: "veh-1", serviceId: "svc-1", items: ALL_OK }, ids);
  expect(() => advance(db, "svc-1", { odometerKm: 900 }, ids)).toThrow("1000 km");
  advance(db, "svc-1", { odometerKm: 1010 }, ids);
  advance(db, "svc-1", {}, ids);
  expect(() => advance(db, "svc-1", { odometerKm: 1005 }, ids)).toThrow(StepError);
  advance(db, "svc-1", { odometerKm: 1060 }, ids);
  expect(getService(db, "svc-1")!.status).toBe("FINALIZADO");
  expect(pendingCount(db)).toBe(4);
  const order = db.all<{ entity: string; payload: string }>("SELECT entity, payload FROM outbox ORDER BY seq").map((r) => (r.entity === "inspection" ? "inspection" : JSON.parse(r.payload).to));
  expect(order).toEqual(["inspection", "EN_CAMINO", "RECOGIDO", "FINALIZADO"]);
});

test("el pull no pisa el avance local pendiente", () => {
  const db = openNodeDb();
  upsertServiceFromServer(db, service());
  recordInspection(db, { vehicleId: "veh-1", serviceId: "svc-1", items: ALL_OK }, ids);
  advance(db, "svc-1", { odometerKm: 1010 }, ids);
  upsertServiceFromServer(db, service({ version: 4, notes: "Nueva indicación" })); // llega del servidor, aún ASIGNADO
  const s = getService(db, "svc-1")!;
  expect(s.status).toBe("EN_CAMINO");
  expect(s.local_state).toBe("pending");
  expect(s.data.notes).toBe("Nueva indicación");
});

test("reasignado mientras estaba sin señal: conflicto visible y el servicio sale de la lista con el pull", async () => {
  const db = openNodeDb();
  upsertServiceFromServer(db, service());
  recordInspection(db, { vehicleId: "veh-1", serviceId: "svc-1", items: ALL_OK }, ids);
  advance(db, "svc-1", { odometerKm: 1010 }, ids);
  const api: SyncApi = {
    push: async (_d, _p, events: PushEvent[]): Promise<PushResult[]> =>
      events.map((e) =>
        e.entity === "service_transition"
          ? { event_id: e.event_id, status: "conflict", code: "version_conflict", message: "El servicio fue reasignado o cancelado mientras estabas sin conexión.", server_record: service({ version: 5 }) }
          : { event_id: e.event_id, status: "acked", entity_version: 1, record: { id: e.entity_id, vehicle_id: "veh-1", service_id: "svc-1", performed_at: e.occurred_at, result: "OK", resolved: false, items: [] } },
      ),
    results: async () => [],
    pull: async () => ({ changes: [{ seq: 9, entity: "service", id: "svc-1", version: 5, op: "delete" }], cursor: "9", has_more: false, entitlements: null }),
    bootstrap: async () => ({ records: [], next: null, cursor: "8", entitlements: null }),
  };
  const engine = new SyncEngine({ db, api, deviceId: "d", isOnline: () => true });
  const st = await engine.sync();
  expect(st.review).toBe(1);
  expect(countByStatus(db).conflict).toBe(1);
  expect(listServices(db)).toHaveLength(0); // ya no es suyo
});

describe("agenda del conductor: servicios agendados a días futuros (10-dic-2026)", () => {
  // 10 de diciembre, 8:00 p. m. en Colombia (01:00 UTC del 11).
  const now = new Date("2026-12-11T01:00:00Z");

  test("separa Hoy, Próximos, pendientes de días anteriores y terminados, en hora de Colombia", () => {
    const db = openNodeDb();
    upsertServiceFromServer(db, service({ id: "hoy", scheduled_start: "2026-12-11T03:30:00Z" })); // 10-dic 10:30 p. m. Colombia
    upsertServiceFromServer(db, service({ id: "dia15", scheduled_start: "2026-12-15T12:00:00Z" }));
    upsertServiceFromServer(db, service({ id: "dia12", scheduled_start: "2026-12-12T12:00:00Z" }));
    upsertServiceFromServer(db, service({ id: "ayer", scheduled_start: "2026-12-09T12:00:00Z" }));
    upsertServiceFromServer(db, service({ id: "fin", scheduled_start: "2026-12-08T12:00:00Z", status: "FINALIZADO" }));
    const sections = groupServices(listServices(db), now);
    expect(sections.map((s) => [s.key, s.data.map((x) => x.id)])).toEqual([
      ["hoy", ["hoy"]],
      ["proximos", ["dia12", "dia15"]],
      ["pendientes", ["ayer"]],
      ["terminados", ["fin"]],
    ]);
  });

  test("un servicio de otro día no se inicia antes de tiempo; el mismo día sí", () => {
    const db = openNodeDb();
    upsertServiceFromServer(db, service({ id: "dia15", scheduled_start: "2026-12-15T12:00:00Z" }));
    const s = getService(db, "dia15")!;
    expect(isForLaterDay(s, now)).toBe(true);
    expect(isForLaterDay(s, new Date("2026-12-15T11:00:00Z"))).toBe(false);
    expect(bogotaDay("2026-12-11T03:30:00Z")).toBe("2026-12-10");
  });
});
