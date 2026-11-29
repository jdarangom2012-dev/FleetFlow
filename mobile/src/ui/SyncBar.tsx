import { Pressable, StyleSheet, Text } from "react-native";

import type { SyncStatus } from "../sync/engine";
import { useTheme } from "./theme";

/** Texto del indicador permanente (docs/02-arquitectura.md). Icono + palabra, nunca solo color. */
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

export function syncLabel(s: SyncStatus, locale = "es-CO"): { text: string; tone: "ok" | "info" | "warn" | "error" } {
  if (s.phase === "syncing") return { text: `⟳ Sincronizando ${s.sentInRun}/${s.totalInRun}`, tone: "info" };
  if (s.phase === "offline") return { text: `⚠ Sin conexión · ${plural(s.pending, "pendiente", "pendientes")}`, tone: "warn" };
  if (s.phase === "stopped") return { text: "⛔ Sincronización detenida · toca para ver", tone: "error" };
  if (s.review > 0) return { text: `⚠ ${s.review} para revisión · toca para ver`, tone: "error" };
  if (s.held > 0) return { text: `⏸ ${plural(s.held, "retenido", "retenidos")} por suspensión`, tone: "warn" };
  if (s.phase === "error") return { text: `⟳ ${plural(s.pending, "pendiente", "pendientes")} · reintento automático`, tone: "warn" };
  if (s.pending > 0) return { text: `● ${plural(s.pending, "pendiente", "pendientes")}`, tone: "info" };
  if (s.lastSyncAt) {
    const t = new Date(s.lastSyncAt).toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "America/Bogota" });
    return { text: `✓ Sincronizado ${t}`, tone: "ok" };
  }
  return { text: "● Sin sincronizar todavía", tone: "info" };
}

export function SyncBar({ status, onPress }: { status: SyncStatus; onPress: () => void }) {
  const { c } = useTheme();
  const { text, tone } = syncLabel(status);
  const bg = { ok: c["success-tint"], info: c["info-tint"], warn: c["warning-tint"], error: c["error-tint"] }[tone];
  const fg = { ok: c.success, info: c.info, warn: c.warning, error: c.error }[tone];
  return (
    <Pressable
      testID="sync-bar"
      accessibilityRole="button"
      accessibilityLabel={`${text}. Abre el centro de sincronización`}
      accessibilityLiveRegion="polite"
      onPress={onPress}
      style={[styles.bar, { backgroundColor: bg, borderColor: fg }]}
    >
      <Text style={{ color: fg, fontWeight: "700", fontSize: 15 }}>{text}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  bar: { minHeight: 44, paddingHorizontal: 16, justifyContent: "center", borderBottomWidth: 1 },
});
