import type { SqlDb } from "../../db/types";
import { activeServiceId } from "../tracking/queue";
import { enqueue, systemClock, type Clock } from "../../sync/outbox";

export type IncidentType = "MECANICA" | "ACCIDENTE" | "VIA" | "PASAJERO" | "OTRA";
export type Severity = "BAJA" | "MEDIA" | "ALTA" | "CRITICA";

export const INCIDENT_TYPES: { value: IncidentType; label: string }[] = [
  { value: "MECANICA", label: "Falla mecánica" },
  { value: "ACCIDENTE", label: "Accidente" },
  { value: "VIA", label: "Problema en la vía" },
  { value: "PASAJERO", label: "Novedad con pasajero" },
  { value: "OTRA", label: "Otra" },
];
export const SEVERITIES: { value: Severity; label: string }[] = [
  { value: "BAJA", label: "Baja" },
  { value: "MEDIA", label: "Media" },
  { value: "ALTA", label: "Alta" },
  { value: "CRITICA", label: "Crítica" },
];

export interface Incident {
  id: string;
  type: IncidentType;
  severity: Severity;
  description: string;
  occurred_at: string;
  latitude: string | null;
  longitude: string | null;
  status: string;
  reported_by: string | null;
  server_version: number | null;
  service_id?: string | null;
  photos?: number;
  local_state: "synced" | "pending" | "conflict";
  deleted: number;
  updated_at: string;
}

export interface IncidentInput {
  type: IncidentType;
  severity: Severity;
  description: string;
}

export class ValidationError extends Error {
  constructor(public fields: Record<string, string>) {
    super("Datos inválidos");
  }
}

export function validate(input: IncidentInput): void {
  const fields: Record<string, string> = {};
  if (!INCIDENT_TYPES.some((t) => t.value === input.type)) fields.type = "Elige el tipo de novedad.";
  if (!SEVERITIES.some((s) => s.value === input.severity)) fields.severity = "Elige la gravedad.";
  const d = input.description.trim();
  if (d.length < 3) fields.description = "Describe la novedad (mínimo 3 caracteres).";
  if (d.length > 1000) fields.description = "Máximo 1.000 caracteres.";
  if (Object.keys(fields).length) throw new ValidationError(fields);
}

type Ids = { newId(): string };

/**
 * Crea la novedad local y su evento de outbox en UNA transacción (ADR-006): o quedan ambos o ninguno.
 * Funciona sin conexión. La fecha original es la del dispositivo.
 */
export function createIncident(db: SqlDb, input: IncidentInput, ids: Ids, clock: Clock = systemClock): Incident {
  validate(input);
  const id = ids.newId();
  const now = clock.now().toISOString();
  const service = activeServiceId(db);
  const payload = { type: input.type, severity: input.severity, description: input.description.trim(), occurred_at: now, ...(service ? { service_id: service } : {}) };
  db.transaction(() => {
    db.run(
      `INSERT INTO incidents (id, type, severity, description, occurred_at, status, local_state, updated_at, service_id)
       VALUES (?, ?, ?, ?, ?, 'ABIERTA', 'pending', ?, ?)`,
      [id, input.type, input.severity, payload.description, now, now, service],
    );
    enqueue(db, { eventId: ids.newId(), entity: "incident", entityId: id, operation: "create", baseVersion: null, payload, occurredAt: now }, clock);
  });
  return getIncident(db, id)!;
}

export function updateIncident(db: SqlDb, id: string, changes: Partial<IncidentInput>, ids: Ids, clock: Clock = systemClock): Incident {
  const current = getIncident(db, id);
  if (!current) throw new Error("La novedad no existe");
  const next = { type: current.type, severity: current.severity, description: current.description, ...changes };
  validate(next);
  const now = clock.now().toISOString();
  db.transaction(() => {
    db.run("UPDATE incidents SET type = ?, severity = ?, description = ?, local_state = 'pending', updated_at = ? WHERE id = ?", [
      next.type,
      next.severity,
      next.description.trim(),
      now,
      id,
    ]);
    enqueue(
      db,
      {
        eventId: ids.newId(),
        entity: "incident",
        entityId: id,
        operation: "update",
        baseVersion: current.server_version,
        payload: { type: next.type, severity: next.severity, description: next.description.trim() },
        occurredAt: now,
      },
      clock,
    );
  });
  return getIncident(db, id)!;
}

export function getIncident(db: SqlDb, id: string): Incident | undefined {
  return db.get<Incident>("SELECT * FROM incidents WHERE id = ?", [id]);
}

export function listIncidents(db: SqlDb): Incident[] {
  return db.all<Incident>(
    "SELECT i.*, (SELECT COUNT(*) FROM incident_photos p WHERE p.incident_id = i.id) AS photos FROM incidents i WHERE deleted = 0 ORDER BY occurred_at DESC",
  );
}

/** Aplica un registro que llega del servidor (pull/ACK). No pisa ediciones locales pendientes. */
export function upsertFromServer(db: SqlDb, data: Record<string, unknown>): void {
  const id = String(data.id);
  const hasPending = (db.get<{ n: number }>(
    "SELECT COUNT(*) AS n FROM outbox WHERE entity_id = ? AND status IN ('pending','sending','retry','conflict','held')",
    [id],
  )?.n ?? 0) > 0;
  const existing = getIncident(db, id);
  if (existing && hasPending) {
    db.run("UPDATE incidents SET server_version = MAX(COALESCE(server_version, 0), ?) WHERE id = ?", [Number(data.version), id]);
    return;
  }
  db.run(
    `INSERT INTO incidents (id, type, severity, description, occurred_at, latitude, longitude, status, reported_by, server_version, local_state, deleted, updated_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'synced', 0, ?)
     ON CONFLICT(id) DO UPDATE SET type = excluded.type, severity = excluded.severity, description = excluded.description,
       occurred_at = excluded.occurred_at, latitude = excluded.latitude, longitude = excluded.longitude, status = excluded.status,
       reported_by = excluded.reported_by, server_version = excluded.server_version, local_state = 'synced', deleted = 0,
       updated_at = excluded.updated_at`,
    [
      id,
      String(data.type),
      String(data.severity),
      String(data.description),
      String(data.occurred_at),
      (data.latitude as string | null) ?? null,
      (data.longitude as string | null) ?? null,
      String(data.status),
      (data.reported_by as string | null) ?? null,
      Number(data.version),
      String(data.updated_at),
    ],
  );
}

export function deleteFromServer(db: SqlDb, id: string): void {
  db.run("UPDATE incidents SET deleted = 1, local_state = 'synced' WHERE id = ?", [id]);
}

export function markConflict(db: SqlDb, id: string): void {
  db.run("UPDATE incidents SET local_state = 'conflict' WHERE id = ?", [id]);
}

// ------------------------------------------------------------------ fotos

export const MAX_PHOTOS = 5;
export type CapturedPhoto = { localUri: string; sha256: string; mime: string };

export function addPhoto(db: SqlDb, incidentId: string, p: CapturedPhoto, ids: Ids, clock: Clock = systemClock): void {
  const n = db.get<{ n: number }>("SELECT COUNT(*) AS n FROM incident_photos WHERE incident_id = ?", [incidentId])?.n ?? 0;
  if (n >= MAX_PHOTOS) throw new Error(`Máximo ${MAX_PHOTOS} fotos.`);
  db.run("INSERT INTO incident_photos (id, incident_id, local_uri, sha256, mime, status, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)", [
    ids.newId(),
    incidentId,
    p.localUri,
    p.sha256,
    p.mime,
    clock.now().toISOString(),
  ]);
}

export interface PhotoRow {
  id: string;
  incident_id: string;
  local_uri: string;
  sha256: string;
  mime: string;
  attempts: number;
}

/** Fotos listas para subir: su novedad ya está en el servidor. `force` ignora la espera. */
export function photosToUpload(db: SqlDb, now: Date, force = false): PhotoRow[] {
  return db.all<PhotoRow>(
    `SELECT p.* FROM incident_photos p WHERE p.status = 'pending'
       AND (? = 1 OR p.next_attempt_at IS NULL OR p.next_attempt_at <= ?)
       AND NOT EXISTS (SELECT 1 FROM outbox o WHERE o.entity = 'incident' AND o.entity_id = p.incident_id AND o.operation = 'create' AND o.status <> 'acked')`,
    [force ? 1 : 0, now.toISOString()],
  );
}

export function pendingPhotos(db: SqlDb): number {
  return db.get<{ n: number }>("SELECT COUNT(*) AS n FROM incident_photos WHERE status = 'pending'")?.n ?? 0;
}

export function photoProblems(db: SqlDb): { id: string; last_error: string | null; description: string }[] {
  return db.all("SELECT p.id, p.last_error, i.description FROM incident_photos p JOIN incidents i ON i.id = p.incident_id WHERE p.status = 'failed'");
}
