import { ScrollView, Text, View } from "react-native";

import type { SyncStatus } from "../../sync/engine";
import type { OutboxRow } from "../../sync/outbox";
import { Button, Card, HelpButton, Screen } from "../../ui/components";
import { syncLabel } from "../../ui/SyncBar";
import { formatCop } from "../expenses/repository";
import { useTheme } from "../../ui/theme";

const REVIEW_LABEL: Record<string, string> = {
  conflict: "Conflicto: alguien más cambió este registro",
  dead_letter: "Rechazado por el servidor",
  held: "Retenido en el servidor: se aplicará cuando la empresa lo habilite",
};

type ReceiptRow = { id: string; status: string; attempts: number; last_error: string | null; amount_cop: number; category: string };

const ENTITY_LABEL: Record<string, string> = { incident: "Novedad", expense: "Gasto", inspection: "Inspección", service_transition: "Servicio" };

export function SyncCenter({ status, review, receipts = [], photos = [], gps, onSyncNow }: { status: SyncStatus; review: OutboxRow[]; receipts?: ReceiptRow[]; photos?: { id: string; last_error: string | null; description: string }[]; gps?: { pending: number; dropped: number; error: string | null }; onSyncNow: () => void }) {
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
        {photos.map((p) => (
          <Card key={p.id}>
            <Text style={{ color: c.error, fontWeight: "700" }}>📷 Una foto no se pudo subir</Text>
            <Text style={{ color: c.text, marginTop: 4 }}>{p.description}</Text>
            <Text style={{ color: c["text-muted"] }}>Motivo: {p.last_error ?? "Archivo no válido"}</Text>
          </Card>
        ))}
        {gps && (gps.pending || gps.dropped || gps.error) ? (
          <Card>
            <Text style={{ color: c.text, fontWeight: "700" }}>📍 Posiciones por enviar: {gps.pending}</Text>
            {gps.error ? <Text style={{ color: c["text-muted"], marginTop: 4 }}>Último intento: {gps.error}</Text> : null}
            {gps.dropped ? <Text style={{ color: c.warning, marginTop: 4 }}>Se descartaron {gps.dropped} posiciones antiguas por falta de espacio.</Text> : null}
          </Card>
        ) : null}
        <Button label="Sincronizar ahora" onPress={onSyncNow} testID="sync-now" />
        {receipts.length ? (
          <>
            <Text style={{ color: c.text, fontSize: 18, fontWeight: "700", marginTop: 16, marginBottom: 8 }}>Fotos de comprobantes por subir</Text>
            {receipts.map((r) => (
              <Card key={r.id}>
                <Text style={{ color: r.status === "failed" ? c.error : c.text, fontWeight: "700" }}>
                  {r.status === "failed" ? "⚠ El servidor no aceptó la foto" : "📎 Esperando para subir"} · {formatCop(r.amount_cop)}
                </Text>
                {r.last_error ? <Text style={{ color: c["text-muted"], marginTop: 4 }}>Último intento: {r.last_error}</Text> : null}
                <Text style={{ color: c["text-muted"], marginTop: 4 }}>
                  {r.status === "failed" ? "Toma una nueva foto del comprobante desde el gasto." : "Se sube solo cuando hay señal. La foto está guardada en el teléfono."}
                </Text>
              </Card>
            ))}
          </>
        ) : null}
        <Text style={{ color: c.text, fontSize: 18, fontWeight: "700", marginTop: 16, marginBottom: 8 }}>Requieren atención</Text>
        {review.length === 0 ? <Text style={{ color: c["text-muted"] }}>Nada pendiente de revisión.</Text> : null}
        {review.map((r) => (
          <Card key={r.event_id}>
            <Text style={{ color: r.status === "held" ? c.warning : c.error, fontWeight: "700" }}>⚠ {REVIEW_LABEL[r.status] ?? r.status}</Text>
            <Text style={{ color: c.text, marginTop: 4 }}>
              {ENTITY_LABEL[r.entity] ?? r.entity} · {new Date(r.occurred_at).toLocaleString("es-CO", { timeZone: "America/Bogota" })}
            </Text>
            {r.last_error ? <Text style={{ color: c["text-muted"], marginTop: 4 }}>{r.last_error}</Text> : null}
            <Text style={{ color: c["text-muted"], marginTop: 4 }}>Tu copia se conserva. Un administrador la revisará; no se reemplaza automáticamente.</Text>
          </Card>
        ))}
      </ScrollView>
    </Screen>
  );
}
