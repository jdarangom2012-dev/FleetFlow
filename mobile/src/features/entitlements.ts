/**
 * Derechos de uso del plan en el teléfono (ADR-024). Solo deciden qué se MUESTRA: el servidor valida siempre.
 * Valen 72 h desde que se recibieron (la ventana del acceso sin conexión); después solo queda lo básico.
 */
import type { Entitlements } from "../api/types";

export const ENTITLEMENTS_TTL_MS = 72 * 3600 * 1000;
const ALWAYS = new Set(["CORE", "INSPECTIONS"]);

export function hasModule(ent: Entitlements | null, code: string, now: Date): boolean {
  if (ALWAYS.has(code)) return true;
  if (!ent || !ent.modules.includes(code) || !ent.received_at) return false;
  const age = now.getTime() - new Date(ent.received_at).getTime();
  return age >= -5 * 60_000 && age <= ENTITLEMENTS_TTL_MS; // un reloj atrasado a propósito no los prolonga
}
