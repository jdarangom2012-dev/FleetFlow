import { FlatList, Text, View } from "react-native";

import { Button, Card, Screen } from "../../ui/components";
import { useTheme } from "../../ui/theme";
import { INCIDENT_TYPES, SEVERITIES, type Incident } from "./repository";

const STATE_LABEL: Record<Incident["local_state"], string> = {
  synced: "✓ Enviada",
  pending: "● Pendiente de envío",
  conflict: "⚠ Requiere revisión",
};

const MANAGED: Record<string, string> = { ABIERTA: "Abierta", EN_GESTION: "En gestión", CERRADA: "Cerrada" };

export function IncidentList({ items, onNew }: { items: Incident[]; onNew: () => void }) {
  const { c } = useTheme();
  return (
    <Screen title="Novedades">
      <Button label="+ Reportar novedad" onPress={onNew} testID="incident-new" />
      <FlatList
        data={items}
        keyExtractor={(i) => i.id}
        ListEmptyComponent={<Text style={{ color: c["text-muted"], marginTop: 16 }}>Aún no hay novedades. Si algo pasa en ruta, repórtalo aquí.</Text>}
        renderItem={({ item }) => (
          <Card>
            <Text style={{ color: c.text, fontWeight: "700", fontSize: 16 }}>
              {INCIDENT_TYPES.find((t) => t.value === item.type)?.label} · {SEVERITIES.find((s) => s.value === item.severity)?.label}
            </Text>
            <Text style={{ color: c.text, marginVertical: 4 }}>{item.description}</Text>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
              <Text style={{ color: c["text-muted"] }}>{new Date(item.occurred_at).toLocaleString("es-CO", { timeZone: "America/Bogota" })}{item.photos ? ` · 📷 ${item.photos}` : ""}</Text>
              <Text style={{ color: item.local_state === "conflict" ? c.error : item.local_state === "pending" ? c.info : c.success, fontWeight: "600" }}>
                {item.local_state === "synced" ? `✓ ${MANAGED[item.status] ?? "Enviada"}` : STATE_LABEL[item.local_state]}
              </Text>
            </View>
          </Card>
        )}
      />
    </Screen>
  );
}
