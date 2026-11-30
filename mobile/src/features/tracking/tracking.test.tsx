import { fireEvent, render, screen } from "@testing-library/react-native";

import { ApiError, type GpsPoint, type GpsResult, type SyncApi } from "../../api/types";
import { openNodeDb } from "../../db/nodeDb";
import { getState, setState } from "../../db/schema";
import type { SqlDb } from "../../db/types";
import { SyncEngine } from "../../sync/engine";
import { ThemeProvider } from "../../ui/theme";
import { listServices, upsertServiceFromServer } from "../services/repository";
import { activeServiceId, DEFAULT_GPS, gpsConfig, gpsStatus, meters, pendingGps, record, shouldStore, toFix, uploadGps, type RawLocation } from "./queue";
import { TrackingCard } from "./TrackingCard";

let n = 0;
const ids = { newId: () => `00000000-0000-4000-b000-${String(++n).padStart(12, "0")}` };
const T0 = Date.parse("2026-12-01T15:00:00Z");

const loc = (secs: number, over: Partial<RawLocation["coords"]> = {}): RawLocation => ({
  timestamp: T0 + secs * 1000,
  coords: { latitude: 6.2 + secs * 0.0001, longitude: -75.57, accuracy: 10, speed: 10, heading: 90, ...over },
});

function withService(status = "EN_CAMINO"): SqlDb {
  const db = openNodeDb();
  upsertServiceFromServer(db, {
    id: "svc-1", reference: "R", customer: "Cliente Ficticio", scheduled_start: "2026-12-01T14:00:00Z", scheduled_end: "2026-12-01T16:00:00Z",
    passengers_count: 1, notes: "", status, version: 1, vehicle: null, odometer_start: 0, stops: [],
  });
  return db;
}

const api = (uploadGpsFn: (d: string, p: GpsPoint[]) => Promise<GpsResult>): SyncApi => ({
  push: async () => [],
  results: async () => [],
  pull: async () => ({ changes: [], cursor: "1", has_more: false, entitlements: null }),
  bootstrap: async () => ({ records: [], next: null, cursor: "0", entitlements: null }),
  uploadGps: uploadGpsFn,
});
const ok = async (_d: string, p: GpsPoint[]): Promise<GpsResult> => ({ accepted: p.length, duplicated: 0, rejected: [], retry: [] });

test("privacidad: fuera de un servicio en curso no se guarda nada", () => {
  for (const st of ["PROGRAMADO", "ASIGNADO", "FINALIZADO", "CANCELADO"]) {
    const db = withService(st);
    expect(record(db, [loc(0)], ids)).toBe(0);
    expect(pendingGps(db)).toBe(0);
  }
  const db = withService();
  expect(activeServiceId(db)).toBe("svc-1");
  db.run("UPDATE services SET local_state = 'conflict'"); // reasignado mientras no había señal
  expect(record(db, [loc(0)], ids)).toBe(0);
});

test("coordenadas inválidas se descartan y la velocidad pasa a km/h", () => {
  expect(toFix(loc(0))!.speed_kmh).toBe(36);
  expect(toFix(loc(0, { speed: -1, heading: -1 }))).toMatchObject({ speed_kmh: null, heading: null });
  for (const bad of [{ latitude: 91 }, { longitude: 181 }, { latitude: NaN }, { accuracy: null }, { latitude: 0, longitude: 0 }]) expect(toFix(loc(0, bad))).toBeNull();
});

test("cada 30 s en movimiento y 120 s detenido", () => {
  const a = toFix(loc(0))!;
  expect(shouldStore(null, a)).toBe(true);
  expect(shouldStore(a, toFix(loc(15))!)).toBe(false);
  expect(shouldStore(a, toFix(loc(30))!)).toBe(true);
  const still = (s: number) => toFix(loc(s, { latitude: 6.2, speed: 0 }))!;
  expect(shouldStore(a, still(60))).toBe(false);
  expect(shouldStore(a, still(120))).toBe(true);
  expect(shouldStore(a, toFix(loc(-5))!)).toBe(false); // reloj o punto atrasado
  expect(meters({ lat: 6.2, lon: -75.57 }, { lat: 6.201, lon: -75.57 })).toBeCloseTo(111, 0);
});

test("una jornada de 8 h sin red queda guardada y se envía por lotes al volver", async () => {
  const db = withService();
  for (let m = 0; m < 8 * 60; m++) record(db, [loc(m * 60), loc(m * 60 + 15), loc(m * 60 + 30)], ids);
  expect(pendingGps(db)).toBe(960); // dos por minuto; el de 15 s se omite
  const sizes: number[] = [];
  await uploadGps(db, api(async (d, p) => (sizes.push(p.length), ok(d, p))), "dev");
  expect(sizes).toEqual([200, 200, 200, 200, 160]);
  expect(pendingGps(db)).toBe(0);
  expect(gpsStatus(db).sentAt).not.toBeNull();
});

test("si se cae la red a mitad, conserva lo no enviado y el reintento no pierde ni repite de más", async () => {
  const db = withService();
  for (let i = 0; i < 450; i++) record(db, [loc(i * 30)], ids);
  let calls = 0;
  await expect(uploadGps(db, api(async (d, p) => { if (++calls === 2) throw new ApiError(0, "network", "Sin conexión"); return ok(d, p); }), "dev")).rejects.toThrow();
  expect(pendingGps(db)).toBe(250);
  await uploadGps(db, api(ok), "dev");
  expect(pendingGps(db)).toBe(0);
});

test("«reintentar» conserva, rechazado y duplicado se borran, sin bucle infinito", async () => {
  const db = withService();
  record(db, [loc(0), loc(30), loc(60)], ids);
  let calls = 0;
  await uploadGps(db, api(async (_d, p) => { calls++; return { accepted: 0, duplicated: 1, rejected: [{ id: p[1].id, code: "outside_trip" }], retry: [p[0].id] }; }), "dev");
  expect(calls).toBe(1);
  expect(pendingGps(db)).toBe(1);
});

test("plan sin GPS o cuenta vencida: conserva las posiciones y muestra el motivo", async () => {
  const db = withService();
  record(db, [loc(0)], ids);
  await uploadGps(db, api(async () => { throw new ApiError(403, "subscription_expired", "La suscripción está vencida"); }), "dev");
  expect(pendingGps(db)).toBe(1);
  expect(gpsStatus(db).error).toContain("vencida");
  await uploadGps(db, api(ok), "dev");
  expect(gpsStatus(db).error).toBeNull();
});

test("dos envíos a la vez comparten uno solo", async () => {
  const db = withService();
  record(db, [loc(0)], ids);
  let calls = 0;
  const slow = api(async (d, p) => { calls++; await new Promise((r) => setTimeout(r, 20)); return ok(d, p); });
  await Promise.all([uploadGps(db, slow, "dev"), uploadGps(db, slow, "dev")]);
  expect(calls).toBe(1);
});

test("tope de almacenamiento: descarta lo más viejo y lo informa", () => {
  const db = withService();
  db.transaction(() => {
    for (let i = 0; i < 20_000; i++) db.run("INSERT INTO gps_points (id, service_id, lat, lon, accuracy, captured_at) VALUES (?, 'svc-1', 6.2, -75.5, 5, ?)", [`x${i}`, "2026-12-01T00:00:00Z"]);
  });
  record(db, [loc(0), loc(30)], ids);
  expect(pendingGps(db)).toBe(20_000);
  expect(gpsStatus(db).dropped).toBe(2);
  expect(db.get("SELECT id FROM gps_points WHERE id = 'x1'")).toBeUndefined();
});

test("la empresa configura los intervalos; valores absurdos se ignoran", () => {
  const db = withService();
  setState(db, "entitlements", JSON.stringify({ gps: { moving_seconds: 10, stopped_seconds: 60 } }));
  expect(gpsConfig(db)).toEqual({ moving_seconds: 10, stopped_seconds: 60 });
  setState(db, "entitlements", JSON.stringify({ gps: { moving_seconds: 0, stopped_seconds: "x" } }));
  expect(gpsConfig(db)).toEqual(DEFAULT_GPS);
});

test("el motor envía las posiciones después del outbox y un fallo del GPS no frena lo demás", async () => {
  const db = withService();
  record(db, [loc(0)], ids);
  const bad = api(async () => { throw new ApiError(500, "error", "Error del servidor"); });
  const st = await new SyncEngine({ db, api: bad, deviceId: "d", isOnline: () => true }).sync();
  expect(st.phase).toBe("synced");
  expect(pendingGps(db)).toBe(1);
  await new SyncEngine({ db, api: api(ok), deviceId: "d", isOnline: () => true }).sync();
  expect(pendingGps(db)).toBe(0);
  expect(getState(db, "last_sync_at")).toBeTruthy();
});

test("la tarjeta pide consentimiento claro antes de activar", async () => {
  const onPress = jest.fn();
  await render(<ThemeProvider><TrackingCard state="needs_consent" onPress={onPress} /></ThemeProvider>);
  expect(screen.getByText(/solo mientras el servicio está en curso/)).toBeTruthy();
  await fireEvent.press(screen.getByText("Aceptar y activar"));
  expect(onPress).toHaveBeenCalled();
});

test("sin permiso, el servicio sigue y se explica", async () => {
  await render(<ThemeProvider><TrackingCard state="denied" onPress={() => undefined} /></ThemeProvider>);
  expect(screen.getByText(/Puedes seguir con el servicio/)).toBeTruthy();
});

test("la lista muestra primero lo pendiente y después lo terminado más reciente", () => {
  const db = withService("FINALIZADO");
  const base = listServices(db)[0].data;
  const add = (id: string, start: string, status: string) => upsertServiceFromServer(db, { ...base, id, scheduled_start: start, status });
  add("viejo", "2026-06-01T14:00:00Z", "FINALIZADO");
  add("manana", "2026-12-03T14:00:00Z", "ASIGNADO");
  add("hoy", "2026-12-02T14:00:00Z", "EN_CAMINO");
  expect(listServices(db).map((s) => s.id)).toEqual(["hoy", "manana", "svc-1", "viejo"]);
});
