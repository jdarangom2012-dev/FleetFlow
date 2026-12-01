/**
 * Borradores por voz o factura (Sprint 09, ADR-028). Se capturan sin conexión, se envían cuando hay señal y el
 * servidor devuelve una PROPUESTA. Nunca crean un gasto solos: la persona revisa y confirma.
 */
import { ApiError, type AiResult, type SyncApi } from "../../api/types";
import { getState, setState } from "../../db/schema";
import type { SqlDb } from "../../db/types";
import { backoffMs } from "../../sync/engine";
import { systemClock, type Clock } from "../../sync/outbox";

export type DraftKind = "VOZ" | "OCR";
export type DraftStatus = "pending" | "sent" | "ready" | "failed" | "quota";

export interface Draft {
  id: string;
  kind: DraftKind;
  local_uri: string;
  sha256: string;
  mime: string;
  captured_at: string;
  status: DraftStatus;
  result: AiResult | null;
  text: string;
  error: string | null;
  attempts: number;
}

type Row = Omit<Draft, "result"> & { result: string | null };
const toDraft = (r: Row): Draft => ({ ...r, result: r.result ? (JSON.parse(r.result) as AiResult) : null });

export const hasAiConsent = (db: SqlDb) => getState(db, "ai_consent") === "1";
export const giveAiConsent = (db: SqlDb) => setState(db, "ai_consent", "1");

export function addDraft(db: SqlDb, d: { kind: DraftKind; localUri: string; sha256: string; mime: string }, ids: { newId(): string }, clock: Clock = systemClock): string {
  if (!hasAiConsent(db)) throw new Error("Falta aceptar el uso de voz o fotos.");
  const id = ids.newId();
  db.run("INSERT INTO ai_drafts (id, kind, local_uri, sha256, mime, captured_at, status, text) VALUES (?, ?, ?, ?, ?, ?, 'pending', '')", [
    id,
    d.kind,
    d.localUri,
    d.sha256,
    d.mime,
    clock.now().toISOString(),
  ]);
  return id;
}

export function listDrafts(db: SqlDb): Draft[] {
  return db.all<Row>("SELECT * FROM ai_drafts ORDER BY captured_at DESC").map(toDraft);
}

export function getDraft(db: SqlDb, id: string): Draft | undefined {
  const r = db.get<Row>("SELECT * FROM ai_drafts WHERE id = ?", [id]);
  return r ? toDraft(r) : undefined;
}

export function removeDraft(db: SqlDb, id: string): void {
  db.run("DELETE FROM ai_drafts WHERE id = ?", [id]);
}

export function pendingDrafts(db: SqlDb): number {
  return db.get<{ n: number }>("SELECT COUNT(*) AS n FROM ai_drafts WHERE status = 'pending'")?.n ?? 0;
}

const ERRORS: Record<string, string> = {
  nothing_found: "No se entendió nada. Intenta de nuevo o regístralo a mano.",
  unreadable_duration: "La grabación es muy corta o muy larga.",
  provider_unavailable: "El servicio no está disponible. Regístralo a mano.",
};

function apply(db: SqlDb, id: string, j: { status: string; text: string; result: AiResult | null; error_code: string }): void {
  if (j.status === "LISTO") db.run("UPDATE ai_drafts SET status = 'ready', text = ?, result = ?, error = NULL WHERE id = ?", [j.text, JSON.stringify(j.result), id]);
  else if (j.status === "FALLIDO") db.run("UPDATE ai_drafts SET status = 'failed', error = ? WHERE id = ?", [ERRORS[j.error_code] ?? "No se pudo leer. Regístralo a mano.", id]);
  else if (j.status === "SIN_CUOTA") db.run("UPDATE ai_drafts SET status = 'quota', error = ? WHERE id = ?", ["Se agotó la cuota del mes. Regístralo a mano.", id]);
  else if (j.status === "CONFIRMADO" || j.status === "DESCARTADO") removeDraft(db, id);
  else db.run("UPDATE ai_drafts SET status = 'sent' WHERE id = ? AND status = 'pending'", [id]);
}

/** Envía lo pendiente y consulta lo enviado. Un fallo aquí nunca frena la sincronización. */
export async function syncDrafts(db: SqlDb, api: SyncApi, clock: Clock = systemClock, random: () => number = Math.random, force = false): Promise<void> {
  if (!api.sendDraft || !api.getDraft) return;
  const rows = db.all<Row & { next_attempt_at: string | null }>(
    "SELECT * FROM ai_drafts WHERE status = 'pending' AND (? = 1 OR next_attempt_at IS NULL OR next_attempt_at <= ?) ORDER BY captured_at",
    [force ? 1 : 0, clock.now().toISOString()],
  );
  for (const r of rows) {
    try {
      apply(db, r.id, await api.sendDraft({ id: r.id, kind: r.kind, local_uri: r.local_uri, sha256: r.sha256, mime: r.mime, captured_at: r.captured_at }));
    } catch (e) {
      const msg = e instanceof Error ? e.message : "Error";
      if (e instanceof ApiError && e.status >= 400 && e.status < 500 && ![401, 403, 429].includes(e.status)) {
        db.run("UPDATE ai_drafts SET status = 'failed', error = ? WHERE id = ?", [msg, r.id]);
        continue;
      }
      db.run("UPDATE ai_drafts SET attempts = attempts + 1, next_attempt_at = ?, error = ? WHERE id = ?", [
        new Date(clock.now().getTime() + backoffMs(r.attempts + 1, random)).toISOString(),
        msg,
        r.id,
      ]);
      if (e instanceof ApiError && (e.status === 0 || e.status === 401)) return;
    }
  }
  for (const r of db.all<Row>("SELECT * FROM ai_drafts WHERE status = 'sent'")) {
    try {
      apply(db, r.id, await api.getDraft(r.id));
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) removeDraft(db, r.id);
      else return;
    }
  }
}
