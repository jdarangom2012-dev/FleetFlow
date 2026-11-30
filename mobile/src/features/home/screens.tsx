import type { ReactNode } from "react";
import { ScrollView, Text, View } from "react-native";

import type { Entitlements } from "../../api/types";
import { Button, Card, HelpButton, Screen } from "../../ui/components";
import { useTheme, type ThemeMode } from "../../ui/theme";

export function HomeScreen({ userName, tenantName, entitlements, onReport }: { userName: string; tenantName: string; entitlements: Entitlements | null; onReport: () => void }) {
  const { c } = useTheme();
  const status = entitlements?.subscription_status;
  const blocked = status === "SUSPENDIDA" || status === "VENCIDA";
  return (
    <Screen title="Inicio">
      <Card>
        <Text style={{ color: c["text-muted"] }}>Empresa</Text>
        <Text style={{ color: c.text, fontSize: 18, fontWeight: "700" }}>{tenantName}</Text>
        <Text style={{ color: c["text-muted"], marginTop: 6 }}>Hola, {userName}. Tus servicios asignados están en la pestaña Servicios.</Text>
      </Card>
      {blocked ? (
        <Card>
          <Text style={{ color: c.warning, fontWeight: "700" }}>{status === "VENCIDA" ? "⏸ Suscripción vencida" : "⏸ Suscripción suspendida"}</Text>
          <Text style={{ color: c.text, marginTop: 4 }}>Puedes seguir registrando. Lo que envíes se guarda en el servidor y se aplica cuando NautilusTech reactive la cuenta. Nada se borra.</Text>
        </Card>
      ) : null}
      <View style={{ flexDirection: "row", alignItems: "center" }}>
        <View style={{ flex: 1 }}>
          <Button label="⚠ Reportar novedad" onPress={onReport} testID="home-report" />
        </View>
        <HelpButton title="Novedad" text="Algo que pasó en la operación: una falla, un accidente, un problema en la vía o con un pasajero. Regístrala estando detenido." />
      </View>
    </Screen>
  );
}

export function MoreScreen({ mode, onMode, onLogout, email, onDocuments, docAlerts = 0, emergency }: { onDocuments?: () => void; docAlerts?: number; emergency?: ReactNode; mode: ThemeMode; onMode: (m: ThemeMode) => void; onLogout: () => void; email: string }) {
  const { c } = useTheme();
  const modes: { value: ThemeMode; label: string }[] = [
    { value: "auto", label: "Automático" },
    { value: "light", label: "Claro" },
    { value: "dark", label: "Oscuro" },
  ];
  return (
    <Screen title="Más">
      <ScrollView>
      {onDocuments ? <Button label={docAlerts ? `! Documentos (${docAlerts} por atender)` : "Documentos"} kind="secondary" onPress={onDocuments} testID="more-documents" /> : null}
      {emergency}
      <Card>
        <View style={{ flexDirection: "row", alignItems: "center", marginBottom: 8 }}>
          <Text style={{ color: c.text, fontWeight: "700", fontSize: 16, flex: 1 }}>Tema</Text>
          <HelpButton title="Tema" text="Claro, oscuro o automático (según el teléfono). Se recuerda tu elección." />
        </View>
        {modes.map((m) => (
          <Button key={m.value} label={mode === m.value ? `✓ ${m.label}` : m.label} kind={mode === m.value ? "primary" : "secondary"} onPress={() => onMode(m.value)} />
        ))}
      </Card>
      <Card>
        <Text style={{ color: c["text-muted"] }}>Sesión</Text>
        <Text style={{ color: c.text, marginBottom: 8 }}>{email}</Text>
        <Button label="Cerrar sesión" kind="secondary" onPress={onLogout} testID="logout" />
        <Text style={{ color: c["text-muted"], marginTop: 6 }}>Si tienes pendientes, se conservan protegidos en el teléfono y se enviarán cuando vuelvas a ingresar.</Text>
      </Card>
      </ScrollView>
    </Screen>
  );
}
