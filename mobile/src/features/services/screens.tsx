import { useState, type ReactNode } from "react";
import { Pressable, ScrollView, SectionList, Text, View } from "react-native";

import type { SqlDb } from "../../db/types";
import { Button, Card, Field, HelpButton, Screen } from "../../ui/components";
import { useTheme } from "../../ui/theme";
import { advance, getService, groupServices, INSPECTION_ITEMS, isForLaterDay, latestInspection, listServices, nextStep, recordInspection, STATUS_LABEL, StepError, type LocalService } from "./repository";

const fmt = (iso: string) => new Date(iso).toLocaleString("es-CO", { timeZone: "America/Bogota", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
/** «lun., 15/12, 07:30»: con el día de la semana para los servicios agendados a futuro. */
const fmtDay = (iso: string) => new Date(iso).toLocaleString("es-CO", { timeZone: "America/Bogota", weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
const fmtLong = (iso: string) => new Date(iso).toLocaleString("es-CO", { timeZone: "America/Bogota", weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit", hour12: false });

const STEP_LABEL: Record<string, string> = { EN_CAMINO: "Iniciar servicio", RECOGIDO: "Registrar recogida", FINALIZADO: "Finalizar servicio" };
const STEP_HELP: Record<string, string> = {
  EN_CAMINO: "Registra la salida con el odómetro del tablero. Necesitas la inspección del vehículo de hoy.",
  RECOGIDO: "Confirma que recogiste a los pasajeros. Hazlo con el vehículo detenido.",
  FINALIZADO: "Registra la llegada con el odómetro final. Debe ser mayor o igual al de salida.",
};

export function ServicesList({ db, onOpen, now }: { db: SqlDb; onOpen: (id: string) => void; now?: Date }) {
  const { c } = useTheme();
  const sections = groupServices(listServices(db), now);
  return (
    <Screen title="Mis servicios">
      <SectionList
        sections={sections}
        keyExtractor={(s) => s.id}
        stickySectionHeadersEnabled={false}
        ListEmptyComponent={<Text style={{ color: c["text-muted"] }}>No tienes servicios asignados. Cuando el administrador te asigne uno, aparecerá aquí, también los agendados para otros días (y sin señal, si ya se descargó).</Text>}
        renderSectionHeader={({ section }) => (
          <Text accessibilityRole="header" style={{ color: c.text, fontWeight: "700", fontSize: 15, marginTop: 12, marginBottom: 4 }}>
            {section.title} ({section.data.length})
          </Text>
        )}
        renderItem={({ item, section }) => {
          const when = section.key === "hoy" ? fmt(item.data.scheduled_start) : fmtDay(item.data.scheduled_start);
          return (
            <Pressable accessibilityRole="button" accessibilityLabel={`Servicio ${item.data.customer} ${when}`} onPress={() => onOpen(item.id)}>
              <Card>
                <Text style={{ color: c.text, fontWeight: "700", fontSize: 16 }}>
                  {when} · {item.data.customer}
                </Text>
                <Text style={{ color: c["text-muted"], marginTop: 2 }}>
                  {item.data.stops[0]?.address} → {item.data.stops[item.data.stops.length - 1]?.address}
                </Text>
                <View style={{ flexDirection: "row", justifyContent: "space-between", marginTop: 6 }}>
                  <Text style={{ color: c.text }}>{item.data.vehicle?.plate ?? ""} · {item.data.passengers_count} pasajeros</Text>
                  <Text style={{ color: item.local_state === "conflict" ? c.error : item.local_state === "pending" ? c.info : c.primary, fontWeight: "700" }}>
                    {item.local_state === "conflict" ? "⚠ Revisión" : item.local_state === "pending" ? `● ${STATUS_LABEL[item.status]} (pendiente)` : STATUS_LABEL[item.status]}
                  </Text>
                </View>
              </Card>
            </Pressable>
          );
        }}
      />
    </Screen>
  );
}

export function ServiceDetail({ db, id, newId, tracking, onBack, onInspect, onChanged, now }: { db: SqlDb; id: string; newId: () => string; tracking?: ReactNode; onBack: () => void; onInspect: () => void; onChanged: () => void; now?: Date }) {
  const { c } = useTheme();
  const [odometer, setOdometer] = useState("");
  const [error, setError] = useState<string | null>(null);
  const s = getService(db, id);
  if (!s) return <Screen title="Servicio"><Text style={{ color: c.text }}>Este servicio ya no está asignado a ti.</Text><Button label="Volver" kind="secondary" onPress={onBack} /></Screen>;
  const step = nextStep(s);
  const needsOdometer = step === "EN_CAMINO" || step === "FINALIZADO";
  const insp = s.data.vehicle ? latestInspection(db, s.data.vehicle.id) : undefined;
  const needsInspection = step === "EN_CAMINO" && !insp;
  const order = ["ASIGNADO", "EN_CAMINO", "RECOGIDO", "FINALIZADO"];
  const reached = order.indexOf(s.status);
  const notYet = step === "EN_CAMINO" && isForLaterDay(s, now);

  const go = () => {
    setError(null);
    try {
      advance(db, s.id, { odometerKm: needsOdometer ? Number(odometer) || (odometer === "0" ? 0 : undefined) : undefined }, { newId });
      setOdometer("");
      onChanged();
    } catch (e) {
      if (e instanceof StepError) setError(e.message);
      else throw e;
    }
  };

  return (
    <Screen title="Servicio">
      <ScrollView keyboardShouldPersistTaps="handled">
        <Button label="← Mis servicios" kind="secondary" onPress={onBack} />
        {s.local_state === "conflict" ? (
          <Card>
            <Text style={{ color: c.error, fontWeight: "700" }}>⚠ Requiere revisión</Text>
            <Text style={{ color: c.text }}>El servicio cambió mientras estabas sin conexión (reasignado o cancelado). Tu registro se conserva en Sincronización.</Text>
          </Card>
        ) : null}
        <Card>
          <Text style={{ color: c.text, fontSize: 18, fontWeight: "700" }}>{s.data.customer}</Text>
          <Text style={{ color: c["text-muted"] }}>{fmt(s.data.scheduled_start)} – {fmt(s.data.scheduled_end)} · {s.data.passengers_count} pasajeros</Text>
          <Text style={{ color: c.text, marginTop: 6 }}>Vehículo: {s.data.vehicle?.plate ?? "—"}</Text>
          {s.data.notes ? <Text style={{ color: c.text, marginTop: 6 }}>Indicaciones: {s.data.notes}</Text> : null}
          {s.data.stops.map((st) => (
            <Text key={st.id} style={{ color: c.text, marginTop: 4 }}>
              {st.kind === "RECOGIDA" ? "📍 Recogida" : st.kind === "DESTINO" ? "🏁 Destino" : "• Parada"}: {st.address}
            </Text>
          ))}
        </Card>
        <Card>
          <Text style={{ color: c.text, fontWeight: "700", marginBottom: 6 }}>Avance</Text>
          {order.map((o, i) => (
            <Text key={o} style={{ color: i <= reached ? c.success : c["text-muted"], fontWeight: i === reached ? "700" : "400" }}>
              {i < reached ? "✓" : i === reached ? "●" : "○"} {STATUS_LABEL[o as keyof typeof STATUS_LABEL]}
            </Text>
          ))}
        </Card>
        {s.status === "EN_CAMINO" || s.status === "RECOGIDO" ? tracking : null}
        {error ? <Text accessibilityRole="alert" style={{ color: c.error, fontWeight: "600", marginBottom: 8 }}>Error: {error}</Text> : null}
        {notYet && s.local_state !== "conflict" ? (
          <Card>
            <Text testID="scheduled-later" style={{ color: c.info, fontWeight: "700" }}>📅 Agendado para el {fmtLong(s.data.scheduled_start)}</Text>
            <Text style={{ color: c.text, marginTop: 4 }}>Ese día podrás hacer la inspección e iniciar el servicio. Si tienes correo registrado, te llegará un recordatorio 24 horas y 3 horas antes.</Text>
          </Card>
        ) : step && s.local_state !== "conflict" ? (
          needsInspection ? (
            <View style={{ flexDirection: "row", alignItems: "center" }}>
              <View style={{ flex: 1 }}>
                <Button label="Hacer inspección del vehículo" onPress={onInspect} testID="go-inspection" />
              </View>
              <HelpButton title="Inspección" text="Revisa llantas, luces, frenos, fluidos y cinturones antes de salir. Si hay una falla crítica, no podrás iniciar hasta que el administrador la resuelva." />
            </View>
          ) : (
            <View>
              {needsOdometer ? (
                <Field label={step === "EN_CAMINO" ? "Odómetro inicial (km)" : "Odómetro final (km)"} help="Lectura del tablero, sin puntos ni decimales." value={odometer} onChangeText={(t) => setOdometer(t.replace(/\D/g, ""))} keyboardType="number-pad" testID="odometer" />
              ) : null}
              <View style={{ flexDirection: "row", alignItems: "center" }}>
                <View style={{ flex: 1 }}>
                  <Button label={STEP_LABEL[step]} onPress={go} testID="advance" />
                </View>
                <HelpButton title={STEP_LABEL[step]} text={STEP_HELP[step]} />
              </View>
            </View>
          )
        ) : null}
      </ScrollView>
    </Screen>
  );
}

export function InspectionForm({ db, serviceId, newId, onDone, onCancel }: { db: SqlDb; serviceId: string; newId: () => string; onDone: () => void; onCancel: () => void }) {
  const { c, radius } = useTheme();
  const s = getService(db, serviceId);
  const [answers, setAnswers] = useState<Record<string, boolean | undefined>>({});
  const [error, setError] = useState<string | null>(null);
  const save = () => {
    try {
      recordInspection(
        db,
        { vehicleId: s!.data.vehicle!.id, serviceId, items: INSPECTION_ITEMS.filter((i) => answers[i.code] !== undefined).map((i) => ({ code: i.code, ok: !!answers[i.code] })) },
        { newId },
      );
      onDone();
    } catch (e) {
      if (e instanceof StepError) setError(e.message);
      else throw e;
    }
  };
  return (
    <Screen title={`Inspección ${s?.data.vehicle?.plate ?? ""}`}>
      <ScrollView>
        <Text style={{ color: c["text-muted"], marginBottom: 8 }}>Revisa cada elemento con el vehículo detenido. Marca «Falla» si algo no está bien.</Text>
        {INSPECTION_ITEMS.map((it) => (
          <Card key={it.code}>
            <Text style={{ color: c.text, fontWeight: "700" }}>
              {it.label} {it.critical ? <Text style={{ color: c["text-muted"], fontWeight: "400" }}>(crítico)</Text> : null}
            </Text>
            <View style={{ flexDirection: "row", gap: 8, marginTop: 8 }}>
              {[true, false].map((ok) => {
                const sel = answers[it.code] === ok;
                return (
                  <Pressable
                    key={String(ok)}
                    accessibilityRole="radio"
                    accessibilityState={{ selected: sel }}
                    accessibilityLabel={`${it.label}: ${ok ? "Bien" : "Falla"}`}
                    onPress={() => setAnswers((a) => ({ ...a, [it.code]: ok }))}
                    style={{ flex: 1, minHeight: 48, borderRadius: radius - 4, borderWidth: 1, alignItems: "center", justifyContent: "center", borderColor: sel ? (ok ? c.success : c.error) : c["border-control"], backgroundColor: sel ? (ok ? c["success-tint"] : c["error-tint"]) : c.surface }}
                  >
                    <Text style={{ color: sel ? (ok ? c.success : c.error) : c.text, fontWeight: "700" }}>{ok ? "✓ Bien" : "✕ Falla"}</Text>
                  </Pressable>
                );
              })}
            </View>
          </Card>
        ))}
        {error ? <Text accessibilityRole="alert" style={{ color: c.error, fontWeight: "600" }}>Error: {error}</Text> : null}
        <Button label="Guardar inspección" onPress={save} testID="inspection-save" />
        <Button label="Cancelar" kind="secondary" onPress={onCancel} />
      </ScrollView>
    </Screen>
  );
}
