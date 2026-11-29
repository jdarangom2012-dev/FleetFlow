import { ScrollView, Text, View } from "react-native";

import type { SyncStatus } from "../../sync/engine";
import type { OutboxRow } from "../../sync/outbox";
import { Button, Card, HelpButton, Screen } from "../../ui/components";
import { syncLabel } from "../../ui/SyncBar";
import { useTheme } from "../../ui/theme";

const REVIEW_LABEL: Record<string, string> = {
  conflict: "Conflicto: alguien más cambió este registro",
  dead_letter: "Rechazado por el servidor",
  held: "Retenido: la suscripción está suspendida",
};

export function SyncCenter({ status, review, onSyncNow }: { status: SyncStatus; review: OutboxRow[]; onSyncNow: () => void }) {
  const { c } = useTheme();
  const { text } = syncLabel(status);
  return (
    <Screen title="Sincronización">
      <ScrollView>
        <Card>
          <View style={{ flexDirection: "row", alignItems: "center" }}>
            <Text style={{ color: c.text, fontSize: 18, fontWeight: "700", flex: 1 }}>{text}</Text>
            <HelpButton
              title="Sincronizar"
              text="Enviar tus pendientes y recibir cambios. Ocurre solo al abrir la app y al recuperar señal. Tus registros quedan guardados en el teléfono aunque no tengas conexión; no borres la app ni los datos."
            />
          </View>
          {status.message ? <Text style={{ color: c["text-muted"], marginTop: 6 }}>{status.message}</Text> : null}
          <Text style={{ color: c["text-muted"], marginTop: 6 }}>Pendientes: {status.pending} · Retenidos: {status.held} · Para revisión: {status.review}</Text>
        </Card>
        <Button label="Sincronizar ahora" onPress={onSyncNow} testID="sync-now" />
        <Text style={{ color: c.text, fontSize: 18, fontWeight: "700", marginTop: 16, marginBottom: 8 }}>Requieren atención</Text>
        {review.length === 0 ? <Text style={{ color: c["text-muted"] }}>Nada pendiente de revisión.</Text> : null}
        {review.map((r) => (
          <Card key={r.event_id}>
            <Text style={{ color: r.status === "held" ? c.warning : c.error, fontWeight: "700" }}>⚠ {REVIEW_LABEL[r.status] ?? r.status}</Text>
            <Text style={{ color: c.text, marginTop: 4 }}>
              {r.entity === "incident" ? "Novedad" : r.entity} · {new Date(r.occurred_at).toLocaleString("es-CO", { timeZone: "America/Bogota" })}
            </Text>
            {r.last_error ? <Text style={{ color: c["text-muted"], marginTop: 4 }}>{r.last_error}</Text> : null}
            <Text style={{ color: c["text-muted"], marginTop: 4 }}>Tu copia se conserva. Un administrador la revisará; no se reemplaza automáticamente.</Text>
          </Card>
        ))}
      </ScrollView>
    </Screen>
  );
}
