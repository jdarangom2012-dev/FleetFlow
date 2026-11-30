/** Documentos en el teléfono: los del conductor y los del vehículo de sus servicios. Solo lectura, sin conexión. */
import { getState } from "../../db/schema";
import type { SqlDb } from "../../db/types";
import { listServices } from "../services/repository";

export interface DocRow {
  key: string;
  owner: string;
  label: string;
  expires_at: string; // AAAA-MM-DD
}

export function upsertDocumentFromServer(db: SqlDb, d: Record<string, unknown>): void {
  db.run(
    `INSERT INTO documents (id, label, number, expires_at) VALUES (?, ?, ?, ?)
     ON CONFLICT(id) DO UPDATE SET label = excluded.label, number = excluded.number, expires_at = excluded.expires_at`,
    [String(d.id), String(d.label), String(d.number ?? ""), String(d.expires_at)],
  );
}

export function removeDocument(db: SqlDb, id: string): void {
  db.run("DELETE FROM documents WHERE id = ?", [id]);
}

export function alertDays(db: SqlDb): number {
  try {
    const days = JSON.parse(getState(db, "entitlements") ?? "{}").doc_alert_days;
    const ok = Array.isArray(days) ? days.filter((n): n is number => typeof n === "number" && n > 0) : [];
    return ok.length ? Math.max(...ok) : 30;
  } catch {
    return 30;
  }
}

/** Días hasta el vencimiento, con el calendario de Colombia (no el del teléfono). */
export function daysLeft(expiresAt: string, now: Date): number {
  const [y, m, d] = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota", year: "numeric", month: "2-digit", day: "2-digit" }).format(now).split("-").map(Number);
  const [ey, em, ed] = expiresAt.split("-").map(Number);
  return Math.round((Date.UTC(ey, em - 1, ed) - Date.UTC(y, m - 1, d)) / 86_400_000);
}

export function docState(expiresAt: string, now: Date, maxDays: number): { level: "expired" | "soon" | "ok"; text: string } {
  const n = daysLeft(expiresAt, now);
  if (n < 0) return { level: "expired", text: `Vencido hace ${-n} día${n === -1 ? "" : "s"}` };
  if (n > maxDays) return { level: "ok", text: "Al día" };
  return { level: "soon", text: n === 0 ? "Vence hoy" : `Vence en ${n} día${n === 1 ? "" : "s"}` };
}

export const formatDate = (iso: string) => iso.split("-").reverse().join("/");

export function listDocuments(db: SqlDb): DocRow[] {
  const mine = db
    .all<{ id: string; label: string; expires_at: string }>("SELECT * FROM documents")
    .map((d) => ({ key: d.id, owner: "Tuyo", label: d.label, expires_at: d.expires_at }));
  const vehicles = new Map<string, DocRow[]>();
  for (const s of listServices(db)) {
    const v = s.data.vehicle;
    if (!v || s.status === "FINALIZADO" || s.status === "CANCELADO" || vehicles.has(v.id)) continue;
    vehicles.set(v.id, (v.documents ?? []).map((d, i) => ({ key: `${v.id}-${i}`, owner: v.plate, label: d.label, expires_at: d.expires_at })));
  }
  return [...mine, ...[...vehicles.values()].flat()].sort((a, b) => a.expires_at.localeCompare(b.expires_at));
}

export function emergencyContact(db: SqlDb): { name: string; phone: string } | null {
  try {
    const e = JSON.parse(getState(db, "entitlements") ?? "{}").emergency;
    return e && typeof e.phone === "string" && /^\+?[0-9 ]{3,19}$/.test(e.phone) ? { name: String(e.name ?? ""), phone: e.phone } : null;
  } catch {
    return null;
  }
}
