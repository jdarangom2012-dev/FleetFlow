/**
 * Servicios asignados e inspecciones en el teléfono (Sprint 03).
 * El avance (salida, recogida, cierre) y la inspección se registran sin conexión: escritura local + outbox
 * en la misma transacción. El servidor decide con la asignación vigente; si cambió, queda para revisión.
 */
import type { SqlDb } from "../../db/types";
import { enqueue, systemClock, type Clock } from "../../sync/outbox";

export type ServiceStatus = "PROGRAMADO" | "ASIGNADO" | "EN_CAMINO" | "RECOGIDO" | "FINALIZADO" | "CANCELADO";

export interface ServiceData {
  id: string;
  reference: string;
  customer: string;
  scheduled_start: string;
  scheduled_end: string;
  passengers_count: number;
  notes: string;
  status: ServiceStatus;
  version: number;
  vehicle: { id: string; plate: string; odometer_km: number; documents?: { label: string; expires_at: string }[] } | null;
  odometer_start: number | null;
  stops: { id: string; sequence: number; kind: string; address: string; status: string }[];
}

export interface LocalService {
  id: string;
  data: ServiceData;
  status: ServiceStatus;
  local_state: "synced" | "pending" | "conflict";
}

export const STATUS_LABEL: Record<ServiceStatus, string> = {
  PROGRAMADO: "Programado",
  ASIGNADO: "Asignado",
  EN_CAMINO: "En camino",
  RECOGIDO: "Recogido",
  FINALIZADO: "Finalizado",
  CANCELADO: "Cancelado",
};

/** Plantilla base (el servidor valida con la plantilla vigente de la empresa). */
export const INSPECTION_ITEMS = [
  { code: "LLANTAS", label: "Llantas (estado y presión)", critical: true },
  { code: "LUCES", label: "Luces y direccionales", critical: false },
  { code: "FRENOS", label: "Frenos y freno de mano", critical: true },
  { code: "FLUIDOS", label: "Aceite, refrigerante y frenos", critical: false },
  { code: "CINTURONES", label: "Cinturones de seguridad", critical: true },
];

type Row = { id: string; data: string; status: ServiceStatus; local_state: LocalService["local_state"] };
const toLocal = (r: Row): LocalService => ({ id: r.id, data: JSON.parse(r.data), status: r.status, local_state: r.local_state });

/** Día (AAAA-MM-DD) en hora de Colombia, sin depender de la zona del teléfono. */
export function bogotaDay(d: Date | string): string {
  return new Date(d).toLocaleDateString("en-CA", { timeZone: "America/Bogota", year: "numeric", month: "2-digit", day: "2-digit" });
}

export interface ServiceSection {
  key: "hoy" | "proximos" | "pendientes" | "terminados";
  title: string;
  data: LocalService[];
}

/**
 * Agenda del conductor: Hoy, Próximos (servicios agendados a días futuros), pendientes de días anteriores
 * y terminados. Solo se devuelven las secciones con servicios.
 */
export function groupServices(items: LocalService[], now: Date = new Date()): ServiceSection[] {
  const today = bogotaDay(now);
  const done = (s: LocalService) => s.status === "FINALIZADO" || s.status === "CANCELADO";
  const sections: ServiceSection[] = [
    { key: "hoy", title: "Hoy", data: items.filter((s) => !done(s) && bogotaDay(s.data.scheduled_start) === today) },
    { key: "proximos", title: "Próximos", data: items.filter((s) => !done(s) && bogotaDay(s.data.scheduled_start) > today) },
    { key: "pendientes", title: "Pendientes de días anteriores", data: items.filter((s) => !done(s) && bogotaDay(s.data.scheduled_start) < today) },
    { key: "terminados", title: "Terminados", data: items.filter(done) },
  ];
  return sections.filter((s) => s.data.length > 0);
}

/** Un servicio agendado para otro día no se inicia antes de tiempo (se ve, pero no se puede salir). */
export function isForLaterDay(s: LocalService, now: Date = new Date()): boolean {
  return bogotaDay(s.data.scheduled_start) > bogotaDay(now);
}

export function listServices(db: SqlDb): LocalService[] {
  // Primero lo que falta por hacer, en orden; después lo terminado, lo más reciente arriba.
  const rows = db.all<Row>("SELECT * FROM services WHERE removed = 0 ORDER BY scheduled_start").map(toLocal);
  const done = (s: LocalService) => s.status === "FINALIZADO" || s.status === "CANCELADO";
  return [...rows.filter((s) => !done(s)), ...rows.filter(done).reverse()];
}

export function getService(db: SqlDb, id: string): LocalService | undefined {
  const r = db.get<Row>("SELECT * FROM services WHERE id = ?", [id]);
  return r ? toLocal(r) : undefined;
}

function pendingTransitions(db: SqlDb, serviceId: string): number {
  return (
    db.get<{ n: number }>(
      "SELECT COUNT(*) AS n FROM outbox WHERE entity = 'service_transition' AND json_extract(payload, '$.service_id') = ? AND status IN ('pending','sending','retry','held')",
      [serviceId],
    )?.n ?? 0
  );
}

/** Llega del servidor. Si hay avance local sin confirmar, se conserva el estado local visible. */
export function upsertServiceFromServer(db: SqlDb, data: Record<string, unknown>): void {
  const d = data as unknown as ServiceData;
  const pending = pendingTransitions(db, d.id) > 0;
  const existing = db.get<{ status: string }>("SELECT status FROM services WHERE id = ?", [d.id]);
  const visible = pending && existing ? existing.status : d.status;
  db.run(
    `INSERT INTO services (id, data, status, server_status, scheduled_start, local_state, removed) VALUES (?, ?, ?, ?, ?, ?, 0)
     ON CONFLICT(id) DO UPDATE SET data = excluded.data, status = excluded.status, server_status = excluded.server_status,
       scheduled_start = excluded.scheduled_start, local_state = excluded.local_state, removed = 0`,
    [d.id, JSON.stringify(d), visible, d.status, d.scheduled_start, pending ? "pending" : "synced"],
  );
}

/** Ya no es del conductor (reasignado o cancelado): sale de su lista; su avance local queda en revisión. */
export function removeService(db: SqlDb, id: string): void {
  db.run("UPDATE services SET removed = 1 WHERE id = ?", [id]);
}

export function markServiceConflict(db: SqlDb, outboxEntityOrServiceId: string): void {
  db.run("UPDATE services SET local_state = 'conflict' WHERE id = ?", [outboxEntityOrServiceId]);
}

// ---------------------------------------------------------------- avance

const NEXT: Partial<Record<ServiceStatus, ServiceStatus>> = { ASIGNADO: "EN_CAMINO", EN_CAMINO: "RECOGIDO", RECOGIDO: "FINALIZADO" };

export function nextStep(s: LocalService): ServiceStatus | null {
  return NEXT[s.status] ?? null;
}

export class StepError extends Error {}

export function advance(db: SqlDb, serviceId: string, opts: { odometerKm?: number }, ids: { newId(): string }, clock: Clock = systemClock): LocalService {
  const s = getService(db, serviceId);
  if (!s) throw new StepError("El servicio no está en el teléfono.");
  const to = nextStep(s);
  if (!to) throw new StepError("Este servicio no tiene un siguiente paso.");
  if (to === "EN_CAMINO") {
    const insp = latestInspection(db, s.data.vehicle?.id ?? "", clock);
    if (!insp) throw new StepError("Haz la inspección del vehículo antes de salir.");
    if (insp.result === "CRITICA" && !insp.resolved) throw new StepError("La inspección tiene un hallazgo crítico. Avisa al administrador: no puedes salir hasta que lo resuelva.");
    if (opts.odometerKm == null) throw new StepError("Registra el odómetro inicial.");
    if (s.data.vehicle && opts.odometerKm < s.data.vehicle.odometer_km) throw new StepError(`El odómetro no puede ser menor que ${s.data.vehicle.odometer_km} km.`);
  }
  if (to === "FINALIZADO") {
    if (opts.odometerKm == null) throw new StepError("Registra el odómetro final.");
    const start = localOdometerStart(db, s);
    if (start != null && opts.odometerKm < start) throw new StepError(`El odómetro final debe ser mayor o igual a ${start} km.`);
  }
  const now = clock.now().toISOString();
  const payload: Record<string, unknown> = { service_id: s.id, to, occurred_at: now };
  if (opts.odometerKm != null) payload.odometer_km = opts.odometerKm;
  db.transaction(() => {
    db.run("UPDATE services SET status = ?, local_state = 'pending' WHERE id = ?", [to, s.id]);
    enqueue(db, { eventId: ids.newId(), entity: "service_transition", entityId: ids.newId(), operation: "create", baseVersion: null, payload, occurredAt: now }, clock);
  });
  return getService(db, s.id)!;
}

function localOdometerStart(db: SqlDb, s: LocalService): number | null {
  if (s.data.odometer_start != null) return s.data.odometer_start;
  const row = db.get<{ v: number | null }>(
    "SELECT json_extract(payload, '$.odometer_km') AS v FROM outbox WHERE entity = 'service_transition' AND json_extract(payload, '$.service_id') = ? AND json_extract(payload, '$.to') = 'EN_CAMINO' ORDER BY seq DESC LIMIT 1",
    [s.id],
  );
  return row?.v ?? null;
}

// ------------------------------------------------------------ inspección

export interface LocalInspection {
  id: string;
  vehicle_id: string;
  performed_at: string;
  result: "OK" | "HALLAZGOS" | "CRITICA";
  resolved: number;
}

export function latestInspection(db: SqlDb, vehicleId: string, clock: Clock = systemClock): LocalInspection | undefined {
  const since = new Date(clock.now().getTime() - 12 * 3600_000).toISOString();
  return db.get<LocalInspection>("SELECT * FROM inspections WHERE vehicle_id = ? AND performed_at >= ? ORDER BY performed_at DESC LIMIT 1", [vehicleId, since]);
}

export function recordInspection(
  db: SqlDb,
  input: { vehicleId: string; serviceId: string | null; items: { code: string; ok: boolean; note?: string }[] },
  ids: { newId(): string },
  clock: Clock = systemClock,
): LocalInspection {
  const missing = INSPECTION_ITEMS.filter((i) => !input.items.some((a) => a.code === i.code));
  if (missing.length) throw new StepError(`Revisa todos los elementos: falta ${missing.map((m) => m.label).join(", ")}.`);
  const critical = INSPECTION_ITEMS.some((i) => i.critical && input.items.find((a) => a.code === i.code)?.ok === false);
  const anyFail = input.items.some((a) => !a.ok);
  const result = critical ? "CRITICA" : anyFail ? "HALLAZGOS" : "OK";
  const id = ids.newId();
  const now = clock.now().toISOString();
  db.transaction(() => {
    db.run("INSERT INTO inspections (id, vehicle_id, service_id, performed_at, result, resolved, items, local_state) VALUES (?, ?, ?, ?, ?, 0, ?, 'pending')", [
      id,
      input.vehicleId,
      input.serviceId,
      now,
      result,
      JSON.stringify(input.items),
    ]);
    enqueue(
      db,
      { eventId: ids.newId(), entity: "inspection", entityId: id, operation: "create", baseVersion: null, payload: { vehicle_id: input.vehicleId, service_id: input.serviceId, performed_at: now, items: input.items }, occurredAt: now },
      clock,
    );
  });
  return db.get<LocalInspection>("SELECT * FROM inspections WHERE id = ?", [id])!;
}

export function upsertInspectionFromServer(db: SqlDb, data: Record<string, unknown>): void {
  db.run(
    `INSERT INTO inspections (id, vehicle_id, service_id, performed_at, result, resolved, items, local_state) VALUES (?, ?, ?, ?, ?, ?, ?, 'synced')
     ON CONFLICT(id) DO UPDATE SET result = excluded.result, resolved = excluded.resolved, local_state = 'synced'`,
    [String(data.id), String(data.vehicle_id), (data.service_id as string | null) ?? null, String(data.performed_at), String(data.result), data.resolved ? 1 : 0, JSON.stringify(data.items ?? [])],
  );
}
