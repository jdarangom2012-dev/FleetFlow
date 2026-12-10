import { Text, View } from "react-native";

import { Button, Card, HelpButton } from "../../ui/components";
import { useTheme } from "../../ui/theme";

export type TrackingState = "off" | "needs_consent" | "on" | "denied" | "blocked" | "services_off" | "error";

const MSG: Record<Exclude<TrackingState, "off">, { title: string; text: string; button?: string }> = {
  needs_consent: {
    title: "📍 Ubicación durante el servicio",
    text: "Tu empresa verá dónde está el vehículo solo mientras el servicio está en curso, también con la pantalla apagada o la app en segundo plano. Al finalizar se apaga sola. Verás una notificación mientras esté activa.",
    button: "Aceptar y activar",
  },
  on: { title: "● Ubicación activa", text: "Se guarda aunque no tengas señal o apagues la pantalla. Se apaga sola al finalizar el servicio." },
  denied: { title: "⚠ Sin permiso de ubicación", text: "Puedes seguir con el servicio, pero tu empresa no verá el recorrido.", button: "Dar permiso" },
  blocked: { title: "⚠ Permiso bloqueado", text: "Actívalo en los ajustes del teléfono: FleetFlow > Permisos > Ubicación.", button: "Abrir ajustes" },
  services_off: { title: "⚠ El GPS del teléfono está apagado", text: "Enciende la ubicación del teléfono y vuelve a intentar.", button: "Reintentar" },
  error: { title: "⚠ No se pudo activar la ubicación", text: "Puedes seguir con el servicio. Intenta de nuevo con la app abierta.", button: "Reintentar" },
};

export function TrackingCard({ state, onPress }: { state: TrackingState; onPress: () => void }) {
  const { c } = useTheme();
  if (state === "off") return null;
  const m = MSG[state];
  return (
    <Card>
      <View style={{ flexDirection: "row", alignItems: "center" }}>
        <Text style={{ color: state === "on" ? c.success : state === "needs_consent" ? c.text : c.warning, fontWeight: "700", flex: 1 }}>{m.title}</Text>
        <HelpButton
          title="Ubicación"
          text="Se usa el GPS del celular solo durante un servicio en curso. No se captura antes ni después. No sirve como rastreador antirrobo ni para sanciones automáticas."
        />
      </View>
      <Text style={{ color: c.text, marginTop: 4 }}>{m.text}</Text>
      {m.button ? <Button label={m.button} onPress={onPress} testID="tracking-action" /> : null}
    </Card>
  );
}
