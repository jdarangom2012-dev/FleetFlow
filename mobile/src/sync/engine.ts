/**
 * Motor de sincronización del dispositivo (docs/02-arquitectura.md, ADR-006).
 *
 * - Push por lotes (100) en orden de creación; resultado individual por evento.
 * - El progreso se basa en ACK reales, nunca en temporizadores.
 * - Errores: red/5xx → reintento con backoff exponencial y jitter (2 s – 5 min);
 *   401 → el cliente API refresca una vez; si persiste, se detiene (sesión);
 *   403 → se detiene y muestra ayuda; 429 → respeta Retry-After.
 * - Conflictos y rechazos nunca se resuelven solos: quedan para revisión humana.
 * - Pull incremental: los cambios y el cursor se guardan en la MISMA transacción.
 */
import { ApiError, type Entitlements, type PushEvent, type PushResult, type SyncApi } from "../api/types";
import { getState, setState } from "../db/schema";
import type { SqlDb } from "../db/types";
import { removeDocument, upsertDocumentFromServer } from "../features/documents/repository";
import { deleteFromServer, markConflict, pendingPhotos, photosToUpload, upsertFromServer } from "../features/incidents/repository";
import { pendingDrafts, syncDrafts } from "../features/ai/drafts";
import { uploadGps } from "../features/tracking/queue";
import { markExpenseConflict, pendingReceipts, receiptsToUpload, upsertAdvanceFromServer, upsertExpenseFromServer } from "../features/expenses/repository";
import { markServiceConflict, removeService, upsertInspectionFromServer, upsertServiceFromServer } from "../features/services/repository";
import { countByStatus, pendingCount, recoverSending, systemClock, type Clock, type OutboxRow } from "./outbox";

export const BATCH_SIZE = 100;
export const MIN_BACKOFF_MS = 2_000;
export const MAX_BACKOFF_MS = 5 * 60_000;

export type SyncPhase = "idle" | "offline" | "syncing" | "synced" | "error" | "stopped";

export interface SyncStatus {
  phase: SyncPhase;
  pending: number;
  sentInRun: number;
  totalInRun: number;
  held: number;
  review: number; // conflictos + rechazados
  lastSyncAt: string | null;
  message: string | null;
  nextRetryAt: string | null;
}

export interface EngineDeps {
  db: SqlDb;
  api: SyncApi;
  deviceId: string;
  isOnline: () => boolean;
  clock?: Clock;
  random?: () => number;
}

type Listener = (s: SyncStatus) => void;

/** Backoff exponencial con jitter completo, acotado entre 2 s y 5 min. */
export function backoffMs(attempts: number, random: () => number = Math.random): number {
  const cap = Math.min(MAX_BACKOFF_MS, MIN_BACKOFF_MS * 2 ** Math.max(0, attempts - 1));
  return Math.round(MIN_BACKOFF_MS + random() * (cap - MIN_BACKOFF_MS));
}

const APPLY: Record<string, { upsert: (db: SqlDb, d: Record<string, unknown>) => void; remove: (db: SqlDb, id: string) => void; conflict: (db: SqlDb, id: string) => void }> = {
  incident: { upsert: upsertFromServer, remove: deleteFromServer, conflict: markConflict },
  service: { upsert: upsertServiceFromServer, remove: removeService, conflict: markServiceConflict },
  // El avance devuelve el servicio actualizado; en conflicto se marca el servicio (no el evento).
  service_transition: {
    upsert: upsertServiceFromServer,
    remove: () => undefined,
    conflict: (db, _id) => undefined,
  },
  inspection: { upsert: upsertInspectionFromServer, remove: () => undefined, conflict: () => undefined },
  expense: { upsert: upsertExpenseFromServer, remove: () => undefined, conflict: markExpenseConflict },
  document: { upsert: upsertDocumentFromServer, remove: removeDocument, conflict: () => undefined },
  advance: { upsert: upsertAdvanceFromServer, remove: () => undefined, conflict: () => undefined },
};

export class SyncEngine {
  private listeners = new Set<Listener>();
  private running: Promise<SyncStatus> | null = null;
  private status: SyncStatus;
  private readonly clock: Clock;
  private readonly random: () => number;

  constructor(private deps: EngineDeps) {
    this.clock = deps.clock ?? systemClock;
    this.random = deps.random ?? Math.random;
    recoverSending(deps.db);
    this.status = this.snapshot("idle", null);
  }

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn);
    fn(this.status);
    return () => this.listeners.delete(fn);
  }

  getStatus(): SyncStatus {
    return this.status;
  }

  entitlements(): Entitlements | null {
    const raw = getState(this.deps.db, "entitlements");
    return raw ? (JSON.parse(raw) as Entitlements) : null;
  }

  /** Dispara una sincronización; si ya hay una en curso, devuelve la misma promesa. */
  sync(): Promise<SyncStatus> {
    if (!this.running) {
      this.running = this.run().finally(() => {
        this.running = null;
      });
    }
    return this.running;
  }

  private emit(phase: SyncPhase, message: string | null, extra: Partial<SyncStatus> = {}) {
    this.status = { ...this.snapshot(phase, message), ...extra };
    for (const l of this.listeners) l(this.status);
  }

  private snapshot(phase: SyncPhase, message: string | null): SyncStatus {
    const c = countByStatus(this.deps.db);
    return {
      phase,
      pending: pendingCount(this.deps.db) + pendingReceipts(this.deps.db) + pendingPhotos(this.deps.db) + pendingDrafts(this.deps.db),
      sentInRun: 0,
      totalInRun: 0,
      held: c.held,
      review: c.conflict + c.dead_letter,
      lastSyncAt: getState(this.deps.db, "last_sync_at") ?? null,
      message,
      nextRetryAt: getState(this.deps.db, "next_retry_at") ?? null,
    };
  }

  private async run(): Promise<SyncStatus> {
    const { db } = this.deps;
    if (!this.deps.isOnline()) {
      this.emit("offline", "Sin conexión. Tus registros están guardados en el teléfono.");
      return this.status;
    }
    const nextRetry = getState(db, "next_retry_at");
    if (nextRetry && new Date(nextRetry) > this.clock.now() && pendingCount(db) > 0 && !this.forceNow) {
      this.emit("error", "Reintento programado.");
      return this.status;
    }
    const force = this.forceNow;
    this.forceNow = false;
    try {
      await this.pushAll();
      await this.uploadReceipts(force);
      // El GPS nunca frena la sincronización: si falla, sus posiciones esperan al próximo intento.
      await uploadGps(db, this.deps.api, this.deps.deviceId, this.clock).catch((e) => console.warn("GPS no enviado", e instanceof Error ? e.message : String(e)));
      await syncDrafts(db, this.deps.api, this.clock, this.random, force).catch((e) => console.warn("Borrador no enviado", e instanceof Error ? e.message : String(e)));
      await this.refreshHeld();
      await this.pullAll();
      setState(db, "last_sync_at", this.clock.now().toISOString());
      db.run("DELETE FROM sync_state WHERE key = 'next_retry_at'");
      setState(db, "failures", "0");
      this.emit("synced", null);
    } catch (e) {
      this.handleError(e);
    }
    return this.status;
  }

  private forceNow = false;

  /** "Sincronizar ahora" del centro de sincronización: ignora la espera del backoff. */
  syncNow(): Promise<SyncStatus> {
    this.forceNow = true;
    return this.sync();
  }

  private handleError(e: unknown) {
    const { db } = this.deps;
    recoverSending(db);
    if (e instanceof ApiError && e.status === 401) {
      this.emit("stopped", "Tu sesión expiró. Inicia sesión de nuevo; tus pendientes se conservan.");
      return;
    }
    if (e instanceof ApiError && e.status === 403) {
      this.emit("stopped", e.message || "No tienes permiso para sincronizar. Pide ayuda al administrador.");
      return;
    }
    if (e instanceof ApiError && e.status === 400 && e.code === "invalid_cursor") {
      db.run("DELETE FROM sync_state WHERE key = 'cursor'"); // se rehará el bootstrap sin borrar el outbox
    }
    const failures = Number(getState(db, "failures") ?? "0") + 1;
    setState(db, "failures", String(failures));
    const waitMs = e instanceof ApiError && e.status === 429 && e.retryAfterSeconds ? e.retryAfterSeconds * 1000 : backoffMs(failures, this.random);
    const next = new Date(this.clock.now().getTime() + waitMs).toISOString();
    setState(db, "next_retry_at", next);
    const offline = e instanceof ApiError && e.status === 0;
    this.emit(offline ? "offline" : "error", offline ? "Sin conexión con el servidor. Reintentaremos automáticamente." : "No se pudo sincronizar. Reintentaremos automáticamente.");
  }

  private toEvent(r: OutboxRow): PushEvent {
    return {
      event_id: r.event_id,
      entity: r.entity,
      entity_id: r.entity_id,
      operation: r.operation,
      base_version: r.base_version,
      schema_version: r.schema_version,
      occurred_at: r.occurred_at,
      payload: JSON.parse(r.payload),
    };
  }

  private async pushAll() {
    const { db, api, deviceId } = this.deps;
    const total = pendingCount(db);
    let sent = 0;
    for (;;) {
      const batch = db.all<OutboxRow>(
        "SELECT * FROM outbox WHERE status IN ('pending','retry') ORDER BY seq LIMIT ?",
        [BATCH_SIZE],
      );
      if (!batch.length) return;
      this.emit("syncing", null, { sentInRun: sent, totalInRun: total });
      db.transaction(() => {
        for (const r of batch) db.run("UPDATE outbox SET status = 'sending', attempts = attempts + 1 WHERE event_id = ?", [r.event_id]);
      });
      const results = await api.push(deviceId, pendingCount(db), batch.map((r) => this.toEvent(r)));
      const byId = new Map(results.map((r) => [r.event_id, r]));
      db.transaction(() => {
        for (const row of batch) this.applyResult(row, byId.get(row.event_id));
      });
      sent += batch.length;
      this.emit("syncing", null, { sentInRun: Math.min(sent, total), totalInRun: total });
      if (batch.some((r) => byId.get(r.event_id)?.status === "retry")) return; // dependencia pendiente: siguiente ciclo
    }
  }

  private applyResult(row: OutboxRow, res: PushResult | undefined) {
    const { db } = this.deps;
    const handler = APPLY[row.entity];
    if (!res) {
      db.run("UPDATE outbox SET status = 'retry' WHERE event_id = ?", [row.event_id]);
      return;
    }
    const store = (status: string, error: string | null = null) =>
      db.run("UPDATE outbox SET status = ?, result = ?, last_error = ? WHERE event_id = ?", [status, JSON.stringify(res), error, row.event_id]);
    switch (res.status) {
      case "acked":
        store("acked");
        if (res.record && handler) {
          if (row.operation === "delete") handler.remove(db, row.entity_id);
          else handler.upsert(db, res.record);
        }
        break;
      case "held":
        store("held", res.message ?? null);
        break;
      case "conflict":
        store("conflict", res.message ?? "Conflicto de versión");
        handler?.conflict(db, row.entity_id);
        if (row.entity === "service_transition") {
          markServiceConflict(db, String(JSON.parse(row.payload).service_id));
          if (res.server_record) upsertServiceFromServer(db, res.server_record);
          markServiceConflict(db, String(JSON.parse(row.payload).service_id));
        }
        break;
      case "retry":
        store("retry", res.code ?? null);
        break;
      default:
        store("dead_letter", res.message ?? res.code ?? "Rechazado");
        handler?.conflict(db, row.entity_id);
        if (row.entity === "service_transition") markServiceConflict(db, String(JSON.parse(row.payload).service_id));
    }
  }

  /** Comprobantes y fotos: se suben cuando su registro ya existe en el servidor. */
  private async uploadReceipts(force = false) {
    const { db, api } = this.deps;
    if (api.uploadReceipt) await this.uploadQueue("receipts", receiptsToUpload(db, this.clock.now(), force), (r) => api.uploadReceipt!(r));
    if (api.uploadPhoto) await this.uploadQueue("incident_photos", photosToUpload(db, this.clock.now(), force), (p) => api.uploadPhoto!(p));
  }

  /** Errores de red reintentan con espera; un archivo inválido queda para revisión y no frena lo demás. */
  private async uploadQueue<T extends { id: string; attempts: number }>(table: "receipts" | "incident_photos", rows: T[], upload: (r: T) => Promise<void>) {
    const { db } = this.deps;
    for (const r of rows) {
      try {
        await upload(r);
        db.run(`UPDATE ${table} SET status = 'uploaded', last_error = NULL WHERE id = ?`, [r.id]);
      } catch (e) {
        console.warn("Archivo no subido", r.id, e instanceof ApiError ? `${e.status} ${e.code}` : "", e instanceof Error ? e.message : String(e));
        if (e instanceof ApiError && e.status >= 400 && e.status < 500 && ![401, 403, 429].includes(e.status)) {
          db.run(`UPDATE ${table} SET status = 'failed', last_error = ? WHERE id = ?`, [e.message, r.id]);
          continue;
        }
        const wait = backoffMs(r.attempts + 1, this.random);
        db.run(`UPDATE ${table} SET attempts = attempts + 1, next_attempt_at = ?, last_error = ? WHERE id = ?`, [
          new Date(this.clock.now().getTime() + wait).toISOString(),
          e instanceof Error ? e.message : "Error",
          r.id,
        ]);
        if (e instanceof ApiError && (e.status === 0 || e.status === 401)) throw e;
      }
    }
  }

  /** Eventos retenidos (suspensión, vencimiento o módulo retirado): se consulta si ya se aplicaron tras la reactivación. */
  private async refreshHeld() {
    const { db, api } = this.deps;
    const held = db.all<OutboxRow>("SELECT * FROM outbox WHERE status = 'held' ORDER BY seq");
    if (!held.length) return;
    const results = await api.results(held.map((h) => h.event_id));
    const byId = new Map(results.map((r) => [r.event_id, r]));
    db.transaction(() => {
      for (const row of held) {
        const res = byId.get(row.event_id);
        if (res && res.status !== "held") this.applyResult(row, res);
      }
    });
  }

  private async pullAll() {
    const { db, api } = this.deps;
    if (!getState(db, "cursor")) {
      await this.bootstrap();
    }
    for (;;) {
      const res = await api.pull(getState(db, "cursor") ?? null);
      db.transaction(() => {
        for (const ch of res.changes) {
          const h = APPLY[ch.entity];
          if (!h) continue;
          if (ch.op === "delete") h.remove(db, ch.id);
          else if (ch.data) h.upsert(db, ch.data);
        }
        setState(db, "cursor", res.cursor); // misma transacción que los cambios
        if (res.entitlements) setState(db, "entitlements", JSON.stringify({ ...res.entitlements, received_at: this.clock.now().toISOString() }));
      });
      if (!res.has_more) return;
    }
  }

  private async bootstrap() {
    const { db, api } = this.deps;
    let page: string | null = null;
    for (;;) {
      const res = await api.bootstrap(page);
      db.transaction(() => {
        for (const r of res.records) APPLY[r.entity]?.upsert(db, r.data);
        if (res.entitlements) setState(db, "entitlements", JSON.stringify({ ...res.entitlements, received_at: this.clock.now().toISOString() }));
        if (res.cursor) setState(db, "cursor", res.cursor);
      });
      if (!res.next) return;
      page = res.next;
    }
  }
}
