import type { SqlDb } from "../db/types";

export type OutboxStatus = "pending" | "sending" | "acked" | "held" | "retry" | "conflict" | "dead_letter";
export type Operation = "create" | "update" | "delete";

export interface OutboxRow {
  event_id: string;
  seq: number;
  entity: string;
  entity_id: string;
  operation: Operation;
  base_version: number | null;
  schema_version: number;
  occurred_at: string;
  payload: string;
  status: OutboxStatus;
  attempts: number;
  next_attempt_at: string | null;
  last_error: string | null;
  result: string | null;
  created_at: string;
}

export interface Clock {
  now(): Date;
}

export const systemClock: Clock = { now: () => new Date() };

/** Agrega un evento al outbox. Debe llamarse DENTRO de la misma transacción que la escritura local. */
export function enqueue(
  db: SqlDb,
  ev: { eventId: string; entity: string; entityId: string; operation: Operation; baseVersion: number | null; payload: object; occurredAt: string },
  clock: Clock = systemClock,
): void {
  const seq = (db.get<{ m: number | null }>("SELECT MAX(seq) AS m FROM outbox")?.m ?? 0) + 1;
  db.run(
    `INSERT INTO outbox (event_id, seq, entity, entity_id, operation, base_version, schema_version, occurred_at, payload, status, created_at)
     VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, 'pending', ?)`,
    [ev.eventId, seq, ev.entity, ev.entityId, ev.operation, ev.baseVersion, ev.occurredAt, JSON.stringify(ev.payload), clock.now().toISOString()],
  );
}

/** Pendientes visibles para la persona: todo lo que todavía no confirmó el servidor. */
export function pendingCount(db: SqlDb): number {
  return db.get<{ n: number }>("SELECT COUNT(*) AS n FROM outbox WHERE status IN ('pending','sending','retry')")?.n ?? 0;
}

export function countByStatus(db: SqlDb): Record<OutboxStatus, number> {
  const out: Record<string, number> = { pending: 0, sending: 0, acked: 0, held: 0, retry: 0, conflict: 0, dead_letter: 0 };
  for (const r of db.all<{ status: string; n: number }>("SELECT status, COUNT(*) AS n FROM outbox GROUP BY status")) out[r.status] = r.n;
  return out as Record<OutboxStatus, number>;
}

/** Tras un cierre forzado, lo que quedó "enviando" vuelve a la cola (el servidor es idempotente). */
export function recoverSending(db: SqlDb): number {
  return db.run("UPDATE outbox SET status = 'retry' WHERE status = 'sending'").changes;
}

export function listForReview(db: SqlDb): OutboxRow[] {
  return db.all<OutboxRow>("SELECT * FROM outbox WHERE status IN ('conflict','dead_letter','held') ORDER BY seq");
}
