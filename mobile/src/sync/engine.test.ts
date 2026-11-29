/**
 * Pruebas obligatorias de desconexión (docs/05-seguridad-qa-roadmap.md) sobre SQLite real (node:sqlite).
 */
import { ApiError } from "../api/types";
import { openNodeDb } from "../db/nodeDb";
import { getState } from "../db/schema";
import type { SqlDb } from "../db/types";
import { createIncident, getIncident, listIncidents, updateIncident } from "../features/incidents/repository";
import { backoffMs, MAX_BACKOFF_MS, MIN_BACKOFF_MS, SyncEngine } from "./engine";
import { countByStatus, pendingCount } from "./outbox";
import { FakeServer } from "./testing/fakeServer";

let n = 0;
const ids = { newId: () => `00000000-0000-4000-8000-${String(++n).padStart(12, "0")}` };

class TestClock {
  t = new Date("2026-11-29T12:00:00Z").getTime();
  now = () => new Date(this.t);
  advance(ms: number) {
    this.t += ms;
  }
}

function setup(path = ":memory:") {
  const db = openNodeDb(path);
  const server = new FakeServer();
  const clock = new TestClock();
  let online = true;
  const engine = new SyncEngine({ db, api: server, deviceId: "dev-1", isOnline: () => online, clock, random: () => 0.5 });
  return { db, server, clock, engine, setOnline: (v: boolean) => (online = v) };
}

const input = { type: "MECANICA" as const, severity: "ALTA" as const, description: "Ruido en el freno" };

test("escritura local y outbox son atómicos", () => {
  const { db } = setup();
  const before = pendingCount(db);
  expect(() => createIncident(db, { ...input, description: "x" }, ids)).toThrow();
  expect(pendingCount(db)).toBe(before);
  expect(listIncidents(db)).toHaveLength(0);
  createIncident(db, input, ids);
  expect(pendingCount(db)).toBe(1);
  expect(listIncidents(db)).toHaveLength(1);
});

test("sin conexión se guarda localmente y se envía al volver la red", async () => {
  const { db, server, engine, setOnline } = setup();
  setOnline(false);
  createIncident(db, input, ids);
  createIncident(db, input, ids);
  const s = await engine.sync();
  expect(s.phase).toBe("offline");
  expect(s.pending).toBe(2);
  expect(server.pushCalls).toBe(0);
  setOnline(true);
  const s2 = await engine.syncNow();
  expect(s2.phase).toBe("synced");
  expect(s2.pending).toBe(0);
  expect(server.records.size).toBe(2);
  expect(listIncidents(db).every((i) => i.local_state === "synced" && i.server_version === 1)).toBe(true);
});

test("ACK perdido: el reintento no duplica", async () => {
  const { db, server, engine } = setup();
  createIncident(db, input, ids);
  server.loseNextAck = true;
  const s = await engine.sync();
  expect(s.phase).toBe("offline");
  expect(server.records.size).toBe(1); // el servidor sí lo aplicó
  expect(countByStatus(db).retry).toBe(1); // el teléfono no lo sabe: queda para reintento
  await engine.syncNow();
  expect(server.records.size).toBe(1);
  expect(server.events.size).toBe(1);
  expect(pendingCount(db)).toBe(0);
});

test("cierre forzado durante el envío: 'sending' se recupera al reiniciar", async () => {
  const path = `${require("node:os").tmpdir()}/ff-crash-${Date.now()}.db`;
  const first = setup(path);
  createIncident(first.db, input, ids);
  first.db.run("UPDATE outbox SET status = 'sending'"); // la app murió a mitad del envío
  first.db.close();
  const db: SqlDb = openNodeDb(path);
  const server = new FakeServer();
  const engine = new SyncEngine({ db, api: server, deviceId: "dev-1", isOnline: () => true, random: () => 0.5 });
  expect(countByStatus(db).retry).toBe(1);
  await engine.sync();
  expect(server.records.size).toBe(1);
  expect(pendingCount(db)).toBe(0);
});

test("72 horas sin conexión: nada se pierde y se conserva la fecha original", async () => {
  const { db, server, engine, clock, setOnline } = setup();
  setOnline(false);
  const created = [];
  for (let h = 0; h < 72; h += 8) {
    created.push(createIncident(db, input, ids, clock));
    clock.advance(8 * 3600_000);
    await engine.sync();
  }
  expect(pendingCount(db)).toBe(created.length);
  setOnline(true);
  await engine.syncNow();
  expect(server.records.size).toBe(created.length);
  const first = server.records.get(created[0].id)!;
  expect(first.data.occurred_at).toBe("2026-11-29T12:00:00.000Z");
});

test("cambio de reloj del teléfono no altera el orden de envío", async () => {
  const { db, server, engine, clock } = setup();
  const a = createIncident(db, input, ids, clock);
  clock.advance(-2 * 3600_000); // alguien atrasó el reloj
  const b = createIncident(db, input, ids, clock);
  const order: string[] = [];
  const orig = server.push.bind(server);
  server.push = async (d, p, evs) => {
    order.push(...evs.map((e) => e.entity_id));
    return orig(d, p, evs);
  };
  await engine.sync();
  expect(order).toEqual([a.id, b.id]); // orden por secuencia local, no por hora
});

test("conflicto de edición: se conserva la copia local y queda para revisión", async () => {
  const { db, server, engine } = setup();
  const inc = createIncident(db, input, ids);
  await engine.sync();
  server.serverEdit(inc.id, { description: "Cambio del despachador" });
  updateIncident(db, inc.id, { description: "Mi corrección offline" }, ids);
  const s = await engine.sync();
  expect(s.review).toBe(1);
  const local = getIncident(db, inc.id)!;
  expect(local.local_state).toBe("conflict");
  expect(local.description).toBe("Mi corrección offline"); // nunca last-write-wins silencioso
});

test("suspensión: los eventos quedan retenidos y se confirman al reactivar", async () => {
  const { db, server, engine } = setup();
  server.suspended = true;
  createIncident(db, input, ids);
  const s = await engine.sync();
  expect(s.held).toBe(1);
  expect(s.pending).toBe(0);
  expect(server.records.size).toBe(0);
  server.reactivate();
  const s2 = await engine.sync();
  expect(s2.held).toBe(0);
  expect(server.records.size).toBe(1);
  expect(countByStatus(db).acked).toBe(1);
});

test("rechazo del servidor (entidad no sincronizable) va a revisión, no se reintenta", async () => {
  const { db, server, engine } = setup();
  db.run(
    `INSERT INTO outbox (event_id, seq, entity, entity_id, operation, base_version, occurred_at, payload, status, created_at)
     VALUES ('e-veh', 1, 'vehicle', 'v1', 'create', NULL, '2026-11-29T00:00:00Z', '{}', 'pending', '2026-11-29T00:00:00Z')`,
  );
  const s = await engine.sync();
  expect(countByStatus(db).dead_letter).toBe(1);
  expect(s.review).toBe(1);
  await engine.syncNow();
  expect(server.pushCalls).toBe(1);
});

test("401: se detiene y conserva pendientes (cerrar sesión no borra datos)", async () => {
  const { db, server, engine } = setup();
  createIncident(db, input, ids);
  server.failNext = new ApiError(401, "token_not_valid", "Sesión expirada");
  const s = await engine.sync();
  expect(s.phase).toBe("stopped");
  expect(pendingCount(db)).toBe(1);
});

test("403: se detiene con mensaje de ayuda", async () => {
  const { db, server, engine } = setup();
  createIncident(db, input, ids);
  server.failNext = new ApiError(403, "device_revoked", "Este dispositivo fue revocado.");
  const s = await engine.sync();
  expect(s.phase).toBe("stopped");
  expect(s.message).toContain("revocado");
});

test("429: respeta Retry-After", async () => {
  const { db, server, engine, clock } = setup();
  createIncident(db, input, ids);
  server.failNext = new ApiError(429, "throttled", "Demasiadas solicitudes", 120);
  await engine.sync();
  const next = new Date(getState(db, "next_retry_at")!).getTime();
  expect(next - clock.now().getTime()).toBe(120_000);
  const waiting = await engine.sync();
  expect(waiting.pending).toBe(1); // no reintenta antes de tiempo
  clock.advance(121_000);
  await engine.sync();
  expect(pendingCount(db)).toBe(0);
});

test("5xx: reintenta con backoff exponencial acotado", async () => {
  expect(backoffMs(1, () => 0)).toBe(MIN_BACKOFF_MS);
  expect(backoffMs(1, () => 1)).toBe(MIN_BACKOFF_MS);
  expect(backoffMs(3, () => 1)).toBe(8_000);
  expect(backoffMs(50, () => 1)).toBe(MAX_BACKOFF_MS);
  const { db, server, engine } = setup();
  createIncident(db, input, ids);
  server.failNext = new ApiError(503, "unavailable", "Mantenimiento");
  const s = await engine.sync();
  expect(s.phase).toBe("error");
  expect(s.nextRetryAt).not.toBeNull();
});

test("pull: cambios de otros y cursor en la misma transacción", async () => {
  const { db, server, engine } = setup();
  const inc = createIncident(db, input, ids);
  await engine.sync();
  server.serverEdit(inc.id, { description: "Actualizada en el panel" });
  await engine.sync();
  expect(getIncident(db, inc.id)!.description).toBe("Actualizada en el panel");
  expect(getState(db, "cursor")).toBe("2");
  expect(engine.entitlements()?.plan).toBe("PROFESIONAL");
});

test("progreso basado en ACK: X/Y nunca supera lo confirmado", async () => {
  const { db, engine } = setup();
  for (let i = 0; i < 130; i++) createIncident(db, input, ids);
  const seen: [number, number][] = [];
  engine.subscribe((s) => s.phase === "syncing" && seen.push([s.sentInRun, s.totalInRun]));
  await engine.sync();
  expect(seen).toContainEqual([100, 130]); // primer lote de 100 confirmado
  expect(seen[seen.length - 1]).toEqual([130, 130]);
  expect(seen.every(([x, y]) => x <= y)).toBe(true);
});

test("sincronizaciones simultáneas no envían dos veces", async () => {
  const { db, server, engine } = setup();
  createIncident(db, input, ids);
  await Promise.all([engine.sync(), engine.sync(), engine.sync()]);
  expect(server.pushCalls).toBe(1);
});
