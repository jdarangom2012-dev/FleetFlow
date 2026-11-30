import { FlatList, Linking, Text, View } from "react-native";

import { Button, Card, HelpButton, Screen } from "../../ui/components";
import { useTheme } from "../../ui/theme";
import { docState, formatDate, type DocRow } from "./repository";

export function DocumentsScreen({ items, maxDays, now = new Date(), onBack }: { items: DocRow[]; maxDays: number; now?: Date; onBack: () => void }) {
  const { c } = useTheme();
  return (
    <Screen title="Documentos">
      <Button label="← Más" kind="secondary" onPress={onBack} />
      <FlatList
        data={items}
        keyExtractor={(d) => d.key}
        ListEmptyComponent={<Text style={{ color: c["text-muted"], marginTop: 12 }}>Aún no hay documentos. Los registra tu empresa; aquí ves los tuyos y los del vehículo asignado.</Text>}
        ListFooterComponent={<Text style={{ color: c["text-muted"], marginTop: 8 }}>Los avisos usan la fecha registrada por tu empresa. No certifican la vigencia legal.</Text>}
        renderItem={({ item }) => {
          const st = docState(item.expires_at, now, maxDays);
          return (
            <Card>
              <Text style={{ color: c["text-muted"] }}>{item.owner}</Text>
              <Text style={{ color: c.text, fontWeight: "700", fontSize: 16 }}>{item.label}</Text>
              <Text style={{ color: st.level === "expired" ? c.error : st.level === "soon" ? c.warning : c.success, fontWeight: "600" }}>
                {st.level === "expired" ? "⛔ " : st.level === "soon" ? "! " : "✓ "}
                {st.text} · {formatDate(item.expires_at)}
              </Text>
            </Card>
          );
        }}
      />
    </Screen>
  );
}

export function EmergencyCard({ contact, open = (url: string) => Linking.openURL(url) }: { contact: { name: string; phone: string } | null; open?: (url: string) => unknown }) {
  const { c } = useTheme();
  return (
    <Card>
      <View style={{ flexDirection: "row", alignItems: "center" }}>
        <Text style={{ color: c.text, fontWeight: "700", flex: 1 }}>Emergencia</Text>
        <HelpButton title="Emergencia" text="Abre el marcador del teléfono. FleetFlow no despacha ayuda ni avisa por ti: la llamada la haces tú. Detén el vehículo primero." />
      </View>
      <Button label="Llamar al 123" onPress={() => open("tel:123")} testID="call-123" />
      {contact ? <Button label={`Llamar a ${contact.name}`} kind="secondary" onPress={() => open(`tel:${contact.phone.replace(/ /g, "")}`)} testID="call-contact" /> : null}
    </Card>
  );
}
