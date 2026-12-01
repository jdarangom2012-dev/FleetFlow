import { useEffect, useRef, useState } from "react";
import { AppState, ScrollView, Text, View } from "react-native";

import type { SqlDb } from "../../db/types";
import { Button, Card, HelpButton, Screen } from "../../ui/components";
import { useTheme } from "../../ui/theme";
import { addDraft, giveAiConsent, hasAiConsent, type Draft } from "./drafts";

export const MAX_SECONDS = 60;

export interface Recorder {
  /** Pide permiso y empieza. Lanza un error con motivo si no se puede. */
  start(): Promise<void>;
  stop(id: string): Promise<{ localUri: string; sha256: string; mime: string } | null>;
  cancel(): Promise<void>;
}

const CONSENT =
  "Tu voz o la foto se envían al servidor de tu empresa para proponer el gasto. Se borran pasados los días que define tu empresa (7 por defecto) después de confirmar o descartar. Siempre revisas antes de guardar.";

export function ConsentCard({ onAccept }: { onAccept: () => void }) {
  const { c } = useTheme();
  return (
    <Card>
      <Text style={{ color: c.text, fontWeight: "700" }}>Antes de empezar</Text>
      <Text style={{ color: c.text, marginVertical: 8 }}>{CONSENT}</Text>
      <Button label="Aceptar" onPress={onAccept} testID="ai-consent" />
    </Card>
  );
}

export function VoiceScreen({ db, newId, recorder, onSaved, onCancel }: { db: SqlDb; newId: () => string; recorder: Recorder; onSaved: () => void; onCancel: () => void }) {
  const { c } = useTheme();
  const [ok, setOk] = useState(hasAiConsent(db));
  const [seconds, setSeconds] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const recording = seconds !== null;
  const live = useRef(false);

  const finish = async () => {
    if (!live.current) return;
    live.current = false;
    setSeconds(null);
    try {
      const r = await recorder.stop(newId());
      if (!r) return;
      addDraft(db, { kind: "VOZ", ...r }, { newId });
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo guardar la grabación.");
    }
  };

  useEffect(() => {
    if (!recording) return;
    const t = setInterval(() => setSeconds((s) => (s === null ? s : s + 1)), 1000);
    return () => clearInterval(t);
  }, [recording]);
  useEffect(() => {
    if (seconds !== null && seconds >= MAX_SECONDS) finish();
  });
  // Al salir de la app se termina y se guarda: el micrófono nunca queda abierto en segundo plano.
  const finishRef = useRef(finish);
  finishRef.current = finish;
  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => {
      if (s === "background") finishRef.current();
    });
    return () => sub.remove();
  }, []);
  useEffect(
    () => () => {
      if (live.current) {
        live.current = false;
        recorder.cancel().catch(() => undefined); // salir de la pantalla no deja el micrófono abierto
      }
    },
    [recorder],
  );

  const start = async () => {
    setError(null);
    try {
      await recorder.start();
      live.current = true;
      setSeconds(0);
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo usar el micrófono.");
    }
  };

  return (
    <Screen title="Gasto por voz">
      <ScrollView>
        <Text style={{ color: c.warning, fontWeight: "600", marginBottom: 8 }}>⚠ Solo con el vehículo detenido.</Text>
        {!ok ? (
          <ConsentCard
            onAccept={() => {
              giveAiConsent(db);
              setOk(true);
            }}
          />
        ) : (
          <Card>
            <View style={{ flexDirection: "row", alignItems: "center" }}>
              <Text style={{ color: c.text, flex: 1 }}>Di en qué gastaste y cuánto. Ejemplo: «Tanqueé ocho galones de ACPM por ciento veinte mil pesos, odómetro 45300».</Text>
              <HelpButton title="Gasto por voz" text="Se guarda aunque no tengas señal. Cuando llegue la propuesta, la revisas y corriges antes de guardar el gasto." />
            </View>
            {recording ? <Text style={{ color: c.error, fontWeight: "700", fontSize: 24, marginVertical: 8 }}>● {seconds} s de {MAX_SECONDS}</Text> : null}
            <Button label={recording ? "Terminar" : "Grabar"} onPress={recording ? finish : start} testID="voice-toggle" />
          </Card>
        )}
        {error ? <Text accessibilityRole="alert" style={{ color: c.error, fontWeight: "600" }}>Error: {error}</Text> : null}
        <Button label="Cancelar" kind="secondary" onPress={onCancel} />
      </ScrollView>
    </Screen>
  );
}

export function ScanScreen({
  db,
  newId,
  capture,
  onSaved,
  onCancel,
}: {
  db: SqlDb;
  newId: () => string;
  capture: (source: "camera" | "library", id: string) => Promise<{ localUri: string; sha256: string; mime: string } | null>;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const { c } = useTheme();
  const [ok, setOk] = useState(hasAiConsent(db));
  const [error, setError] = useState<string | null>(null);
  const take = async (source: "camera" | "library") => {
    setError(null);
    try {
      const r = await capture(source, newId());
      if (!r) return;
      addDraft(db, { kind: "OCR", ...r }, { newId });
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo tomar la foto.");
    }
  };
  return (
    <Screen title="Leer factura">
      <ScrollView>
        {!ok ? (
          <ConsentCard
            onAccept={() => {
              giveAiConsent(db);
              setOk(true);
            }}
          />
        ) : (
          <Card>
            <View style={{ flexDirection: "row", alignItems: "center" }}>
              <Text style={{ color: c.text, flex: 1 }}>Toma la factura completa, derecha y con buena luz. La foto queda como comprobante del gasto.</Text>
              <HelpButton title="Leer factura" text="Se guarda aunque no tengas señal. Cuando llegue la propuesta, la revisas y corriges antes de guardar el gasto." />
            </View>
            <Button label="📷 Tomar foto" onPress={() => take("camera")} testID="scan-camera" />
            <Button label="🖼 Galería" kind="secondary" onPress={() => take("library")} />
          </Card>
        )}
        {error ? <Text accessibilityRole="alert" style={{ color: c.error, fontWeight: "600" }}>Error: {error}</Text> : null}
        <Button label="Cancelar" kind="secondary" onPress={onCancel} />
      </ScrollView>
    </Screen>
  );
}

const LABEL: Record<Draft["status"], string> = {
  pending: "● Se enviará cuando haya señal",
  sent: "◐ Leyendo…",
  ready: "✓ Listo para revisar",
  failed: "⚠ No se pudo leer",
  quota: "⏸ Cuota agotada",
};

export function DraftCard({ d, onReview, onDiscard }: { d: Draft; onReview: () => void; onDiscard: () => void }) {
  const { c } = useTheme();
  return (
    <Card>
      <Text style={{ color: c.text, fontWeight: "700" }}>{d.kind === "VOZ" ? "🎤 Gasto por voz" : "📄 Factura"}</Text>
      <Text style={{ color: d.status === "ready" ? c.success : d.status === "failed" || d.status === "quota" ? c.warning : c.info, fontWeight: "600" }}>{LABEL[d.status]}</Text>
      {d.error && d.status !== "sent" ? <Text style={{ color: c["text-muted"] }}>{d.error}</Text> : null}
      <View style={{ flexDirection: "row", gap: 8 }}>
        {d.status === "ready" || d.status === "failed" || d.status === "quota" ? (
          <View style={{ flex: 1 }}>
            <Button label={d.status === "ready" ? "Revisar" : "Registrar a mano"} onPress={onReview} testID={`draft-review-${d.id}`} />
          </View>
        ) : null}
        <View style={{ flex: 1 }}>
          <Button label="Descartar" kind="secondary" onPress={onDiscard} testID={`draft-discard-${d.id}`} />
        </View>
      </View>
    </Card>
  );
}
