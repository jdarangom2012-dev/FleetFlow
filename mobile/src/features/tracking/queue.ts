/**
 * Cola de posiciones (Sprint 07, ADR-026). Funciona sin red y con la pantalla apagada.
 * Privacidad: solo se guarda durante un servicio en curso del conductor. Va aparte del outbox: son muchas
 * posiciones y perder una no debe frenar un gasto o un cierre.
 */
import { ApiError, type GpsPoint, type SyncApi } from "../../api/types";
import { getState, setState } from "../../db/schema";
import type { SqlDb } from "../../db/types";
import { systemClock, type Clock } from "../../sync/outbox";

export const GPS_BATCH = 200;
export const GPS_CAP = 20_000; // unos 7 días de jornada sin señal
export const DEFAULT_GPS = { moving_seconds: 30, stopped_seconds: 120 };

export interface RawLocation {
  timestamp: number;
  coords: { latitude: number; longitude: number; accuracy: number | null; speed: number | null; heading: number | null };
}

export interface Fix {
  lat: number;
  lon: number;
  accuracy: number;
  speed_kmh: number | null;
  heading: number | null;
  at: number;
}

/** Servicio en curso del conductor (según el teléfono); null = no se captura nada. */
export function activeServiceId(db: SqlDb): string | null {
  return (
    db.get<{ id: string }>(
      "SELECT id FROM services WHERE removed = 0 AND local_state <> 'conflict' AND status IN ('EN_CAMINO','RECOGIDO') ORDER BY scheduled_start LIMIT 1",
    )?.id ?? null
  );
}

export function toFix(l: RawLocation): Fix | null {
  const { latitude, longitude, accuracy, speed, heading } = l.coords;
  if (![latitude, longitude, l.timestamp].every(Number.isFinite) || accuracy == null || !Number.isFinite(accuracy) || accuracy < 0) return null;
  if (Math.abs(latitude) > 90 || Math.abs(longitude) > 180 || (latitude === 0 && longitude === 0)) return null;
  return {
    lat: latitude,
    lon: longitude,
    accuracy,
    speed_kmh: speed != null && Number.isFinite(speed) && speed >= 0 ? Math.round(speed * 36) / 10 : null,
    heading: heading != null && Number.isFinite(heading) && heading >= 0 ? heading % 360 : null,
    at: l.timestamp,
  };
}

export function meters(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const rad = Math.PI / 180;
  const x = (b.lon - a.lon) * rad * Math.cos(((a.lat + b.lat) / 2) * rad);
  const y = (b.lat - a.lat) * rad;
  return Math.hypot(x, y) * 6_371_000;
}

/** Ahorra batería y datos: cada 30 s en movimiento y 120 s detenido (configurable por la empresa). */
export function shouldStore(prev: Fix | null, next: Fix, cfg = DEFAULT_GPS): boolean {
  if (!prev) return true;
  const dt = (next.at - prev.at) / 1000;
  if (dt <= 0) return false;
  const moving = (next.speed_kmh ?? 0) >= 5 || meters(prev, next) >= Math.max(25, next.accuracy);
  return dt + 2 >= (moving ? cfg.moving_seconds : cfg.stopped_seconds);
}

export function gpsConfig(db: SqlDb): typeof DEFAULT_GPS {
  try {
    const g = JSON.parse(getState(db, "entitlements") ?? "{}").gps;
    const ok = (n: unknown): n is number => typeof n === "number" && n >= 5 && n <= 3600;
    return g && ok(g.moving_seconds) && ok(g.stopped_seconds) ? { moving_seconds: g.moving_seconds, stopped_seconds: g.stopped_seconds } : DEFAULT_GPS;
  } catch {
    return DEFAULT_GPS;
  }
}

/** Guarda las posiciones útiles. Devuelve cuántas guardó. */
export function record(db: SqlDb, locations: RawLocation[], ids: { newId(): string }): number {
  const service = activeServiceId(db);
  if (!service) return 0;
  const cfg = gpsConfig(db);
  const lastRaw = getState(db, "gps_last");
  const last: (Fix & { service: string }) | null = lastRaw ? JSON.parse(lastRaw) : null;
  let prev: Fix | null = last && last.service === service ? last : null;
  let n = 0;
  db.transaction(() => {
    for (const l of [...locations].sort((a, b) => a.timestamp - b.timestamp)) {
      const f = toFix(l);
      if (!f || !shouldStore(prev, f, cfg)) continue;
      db.run("INSERT INTO gps_points (id, service_id, lat, lon, accuracy, speed_kmh, heading, captured_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [
        ids.newId(),
        service,
        f.lat,
        f.lon,
        f.accuracy,
        f.speed_kmh,
        f.heading,
        new Date(f.at).toISOString(),
      ]);
      prev = f;
      n++;
    }
    if (n && prev) setState(db, "gps_last", JSON.stringify({ ...prev, service }));
    const extra = pendingGps(db) - GPS_CAP;
    if (extra > 0) {
      db.run("DELETE FROM gps_points WHERE seq IN (SELECT seq FROM gps_points ORDER BY seq LIMIT ?)", [extra]);
      setState(db, "gps_dropped", String(Number(getState(db, "gps_dropped") ?? "0") + extra));
    }
  });
  return n;
}

export function pendingGps(db: SqlDb): number {
  return db.get<{ n: number }>("SELECT COUNT(*) AS n FROM gps_points")?.n ?? 0;
}

type Row = { seq: number; id: string; service_id: string; lat: number; lon: number; accuracy: number; speed_kmh: number | null; heading: number | null; captured_at: string };

let uploading: Promise<void> | null = null;

/** Envía lo pendiente por lotes. Una sola subida a la vez (interfaz y segundo plano comparten esta cola). */
export function uploadGps(db: SqlDb, api: SyncApi, deviceId: string, clock: Clock = systemClock): Promise<void> {
  if (!api.uploadGps) return Promise.resolve();
  uploading ??= send(db, api, deviceId, clock).finally(() => {
    uploading = null;
  });
  return uploading;
}

async function send(db: SqlDb, api: SyncApi, deviceId: string, clock: Clock): Promise<void> {
  let after = 0;
  for (;;) {
    const rows = db.all<Row>("SELECT * FROM gps_points WHERE seq > ? ORDER BY seq LIMIT ?", [after, GPS_BATCH]);
    if (!rows.length) return;
    after = rows[rows.length - 1].seq;
    const points: GpsPoint[] = rows.map(({ seq: _seq, ...p }) => p);
    let res;
    try {
      res = await api.uploadGps!(deviceId, points);
    } catch (e) {
      setState(db, "gps_error", e instanceof Error ? e.message : "Error");
      if (e instanceof ApiError && e.status >= 400 && e.status < 500 && e.status !== 401 && e.status !== 429) return; // plan o cuenta: se conservan
      throw e;
    }
    // Se borra lo que el servidor ya tiene o nunca aceptará; «reintentar» espera a que llegue la salida del servicio.
    const keep = new Set(res.retry);
    db.transaction(() => {
      for (const r of rows) if (!keep.has(r.id)) db.run("DELETE FROM gps_points WHERE seq = ?", [r.seq]);
      setState(db, "gps_sent_at", clock.now().toISOString());
      db.run("DELETE FROM sync_state WHERE key = 'gps_error'");
    });
  }
}

export function gpsStatus(db: SqlDb) {
  return {
    pending: pendingGps(db),
    dropped: Number(getState(db, "gps_dropped") ?? "0"),
    error: getState(db, "gps_error") ?? null,
    sentAt: getState(db, "gps_sent_at") ?? null,
  };
}

export const hasConsent = (db: SqlDb) => getState(db, "gps_consent") === "1";
export const setConsent = (db: SqlDb, on: boolean) => setState(db, "gps_consent", on ? "1" : "0");
