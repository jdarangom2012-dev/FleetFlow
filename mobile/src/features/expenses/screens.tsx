import { useState } from "react";
import { FlatList, Pressable, ScrollView, Text, View } from "react-native";

import type { Entitlements } from "../../api/types";
import type { SqlDb } from "../../db/types";
import { Button, Card, Choice, Field, HelpButton, Screen } from "../../ui/components";
import { useTheme } from "../../ui/theme";
import { hasModule } from "../entitlements";
import { listDrafts, removeDraft, type Draft } from "../ai/drafts";
import { DraftCard } from "../ai/screens";
import { listServices } from "../services/repository";
import {
  addReceipt,
  CATEGORIES,
  createExpense,
  estimatedBalance,
  ExpenseValidationError,
  formatCop,
  formatKm,
  formatQuantity,
  FUEL_TYPES,
  listExpenses,
  type LocalExpense,
} from "./repository";

const STATUS: Record<string, { label: string; tone: "success" | "error" | "info" | "text-muted" }> = {
  PENDIENTE: { label: "● Pendiente de aprobación", tone: "info" },
  APROBADO: { label: "✓ Aprobado", tone: "success" },
  RECHAZADO: { label: "✕ Rechazado", tone: "error" },
  ANULADO: { label: "⊘ Anulado", tone: "text-muted" },
};

export function ExpensesScreen({
  db,
  entitlements,
  onNew,
  onVoice,
  onScan,
  onReview,
  onDiscard,
}: {
  db: SqlDb;
  entitlements: Entitlements | null;
  onNew: () => void;
  onVoice?: () => void;
  onScan?: () => void;
  onReview?: (d: Draft) => void;
  onDiscard?: (d: Draft) => void;
}) {
  const { c } = useTheme();
  const items = listExpenses(db);
  const b = estimatedBalance(db);
  // Base (anticipos): desde el plan Profesional. Si la empresa bajó de plan, lo ya recibido se sigue viendo.
  const showBalance = hasModule(entitlements, "SETTLEMENTS", new Date()) || b.advances > 0;
  return (
    <Screen title="Gastos">
      {showBalance ? (
      <Card>
        <View style={{ flexDirection: "row", alignItems: "center" }}>
          <Text style={{ color: c.text, fontWeight: "700", flex: 1 }}>Te queda de la base: {formatCop(b.balance)}</Text>
          <HelpButton
            title="Base y saldo"
            text="La base es la plata que te entregan para peajes y gastos del camino. Te queda = base recibida menos gastos aprobados, sin contar lo ya liquidado. Si es negativo, la empresa te reembolsa. Es un valor estimado: la liquidación oficial la hace la empresa."
          />
        </View>
        <Text style={{ color: c["text-muted"] }}>
          Base recibida {formatCop(b.advances)} · Aprobados {formatCop(b.approved)} · Pendientes {formatCop(b.pending)}
        </Text>
      </Card>
      ) : null}
      <Button label="+ Registrar gasto" onPress={onNew} testID="expense-new" />
      <View style={{ flexDirection: "row", gap: 8 }}>
        {onVoice && hasModule(entitlements, "VOICE", new Date()) ? (
          <View style={{ flex: 1 }}>
            <Button label="🎤 Gasto por voz" kind="secondary" onPress={onVoice} testID="expense-voice" />
          </View>
        ) : null}
        {onScan && hasModule(entitlements, "OCR", new Date()) ? (
          <View style={{ flex: 1 }}>
            <Button label="📄 Leer factura" kind="secondary" onPress={onScan} testID="expense-scan" />
          </View>
        ) : null}
      </View>
      {listDrafts(db).map((d) => (
        <DraftCard key={d.id} d={d} onReview={() => onReview?.(d)} onDiscard={() => onDiscard?.(d)} />
      ))}
      <FlatList
        data={items}
        keyExtractor={(e) => e.id}
        ListEmptyComponent={<Text style={{ color: c["text-muted"], marginTop: 12 }}>Aún no hay gastos. Gasto = dinero pagado en la operación.</Text>}
        renderItem={({ item }) => <ExpenseRow e={item} />}
      />
    </Screen>
  );
}

function ExpenseRow({ e }: { e: LocalExpense }) {
  const { c } = useTheme();
  const st = e.local_state === "conflict" ? { label: "⚠ Requiere revisión", tone: "error" as const } : STATUS[e.status];
  const cat = CATEGORIES.find((x) => x.code === e.data.category)?.label ?? e.data.category;
  return (
    <Card>
      <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
        <Text style={{ color: c.text, fontWeight: "700", fontSize: 18 }}>{formatCop(e.data.amount_cop)}</Text>
        <Text style={{ color: c[st.tone], fontWeight: "700" }}>{e.local_state === "pending" ? "● Pendiente de envío" : st.label}</Text>
      </View>
      <Text style={{ color: c.text }}>
        {cat}
        {e.data.vendor_name ? ` · ${e.data.vendor_name}` : ""}
      </Text>
      {e.data.fuel ? <Text style={{ color: c["text-muted"] }}>⛽ {formatQuantity(e.data.fuel.quantity)} {e.data.fuel.unit === "GAL" ? "gal" : "L"} · {formatKm(e.data.fuel.odometer_km)}</Text> : null}
      <Text style={{ color: c["text-muted"] }}>
        {new Date(e.data.occurred_at).toLocaleString("es-CO", { timeZone: "America/Bogota" })} · {e.receiptsLocal || e.data.receipts ? "📎 con comprobante" : "sin comprobante"}
      </Text>
      {e.data.status_reason ? <Text style={{ color: c.error, marginTop: 4 }}>Motivo: {e.data.status_reason}</Text> : null}
    </Card>
  );
}

export function ExpenseForm({
  db,
  newId,
  onSaved,
  onCancel,
  capture,
  draft,
  onDraftUsed,
}: {
  db: SqlDb;
  newId: () => string;
  onSaved: () => void;
  onCancel: () => void;
  draft?: Draft;
  onDraftUsed?: (d: Draft, confirmed: boolean) => void;
  capture: (source: "camera" | "library", id: string) => Promise<{ localUri: string; sha256: string; mime: string } | null>;
}) {
  const { c } = useTheme();
  const vehicles = [...new Map(listServices(db).filter((s) => s.data.vehicle).map((s) => [s.data.vehicle!.id, s.data.vehicle!])).values()];
  const [vehicleId, setVehicleId] = useState<string | null>(vehicles[0]?.id ?? null);
  const p = draft?.result ?? null; // propuesta: se muestra para revisar, nunca se guarda sola
  const miles = (v: number) => formatCop(v).replace("$", "").trim();
  const [category, setCategory] = useState<string | null>(p?.category ?? null);
  const [amount, setAmount] = useState(p?.amount_cop ? miles(p.amount_cop) : "");
  const [vendor, setVendor] = useState(p?.vendor_name ?? "");
  const [fuelType, setFuelType] = useState<string | null>(p?.fuel?.fuel_type ?? null);
  const [quantity, setQuantity] = useState(p?.fuel?.quantity?.replace(".", ",") ?? "");
  const [unit, setUnit] = useState<"GAL" | "L">(p?.fuel?.unit ?? "GAL");
  const [odometer, setOdometer] = useState(p?.fuel?.odometer_km ? String(p.fuel.odometer_km) : "");
  const [when, setWhen] = useState<"capture" | "invoice">("capture");
  const [fullTank, setFullTank] = useState(false);
  const [receipt, setReceipt] = useState<{ localUri: string; sha256: string; mime: string } | null>(
    draft?.kind === "OCR" ? { localUri: draft.local_uri, sha256: draft.sha256, mime: draft.mime } : null,
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState<string | null>(null);
  const isFuel = category === "COMBUSTIBLE";

  if (!vehicles.length) {
    return (
      <Screen title="Registrar gasto">
        <Text style={{ color: c.text }}>No tienes un vehículo asignado en tus servicios. Pide al despachador que te asigne uno.</Text>
        <Button label="Volver" kind="secondary" onPress={onCancel} />
      </Screen>
    );
  }

  const takePhoto = async (source: "camera" | "library") => {
    try {
      const r = await capture(source, newId());
      if (r) setReceipt(r);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "No se pudo tomar la foto.");
    }
  };

  const save = () => {
    try {
      const exp = createExpense(
        db,
        {
          vehicleId: vehicleId!,
          category: category ?? "",
          amountText: amount,
          vendorName: vendor,
          aiJobId: draft?.status === "ready" ? draft.id : null,
          occurredAt: when === "invoice" && p?.date ? `${p.date}T17:00:00.000Z` : draft?.captured_at,
          fuel: isFuel ? { fuelType: fuelType ?? "", quantityText: quantity, unit, odometerText: odometer, fullTank } : null,
        },
        { newId },
      );
      if (receipt) addReceipt(db, { expenseId: exp.id, ...receipt }, { newId });
      if (draft) {
        removeDraft(db, draft.id);
        onDraftUsed?.(draft, true);
      }
      onSaved();
    } catch (e) {
      if (e instanceof ExpenseValidationError) setErrors(e.fields);
      else throw e;
    }
  };

  return (
    <Screen title="Registrar gasto">
      <ScrollView keyboardShouldPersistTaps="handled">
        <Text style={{ color: c["text-muted"], marginBottom: 8 }}>Regístralo con el vehículo detenido. Se guarda en el teléfono aunque no tengas señal.</Text>
        {draft ? (
          <Card>
            <Text style={{ color: c.warning, fontWeight: "700" }}>⚠ Revisa antes de guardar</Text>
            {draft.kind === "VOZ" && draft.text ? <Text style={{ color: c.text, marginTop: 4 }}>Escuché: «{draft.text}»</Text> : null}
            {p?.warnings.map((w) => <Text key={w} style={{ color: c.text, marginTop: 4 }}>• {w}</Text>)}
            {p?.missing.length ? <Text style={{ color: c["text-muted"], marginTop: 4 }}>Completa lo que quedó vacío.</Text> : null}
          </Card>
        ) : null}
        {p?.amount_options.length ? <Choice label="¿Cuál es el valor?" options={p.amount_options.map((v) => ({ value: miles(v), label: formatCop(v) }))} value={amount || null} onChange={setAmount} /> : null}
        {p?.date ? (
          <Choice
            label="Fecha del gasto"
            options={[
              { value: "capture" as const, label: "Cuando tomé la foto" },
              { value: "invoice" as const, label: `${p.date.split("-").reverse().join("/")} (factura)` },
            ]}
            value={when}
            onChange={setWhen}
          />
        ) : null}
        {vehicles.length > 1 ? <Choice label="Vehículo" options={vehicles.map((v) => ({ value: v.id, label: v.plate }))} value={vehicleId} onChange={setVehicleId} /> : <Text style={{ color: c.text, marginBottom: 8 }}>Vehículo: {vehicles[0].plate}</Text>}
        <Choice label="Categoría" help="En qué se gastó el dinero." options={CATEGORIES.map((x) => ({ value: x.code, label: x.label }))} value={category} onChange={setCategory} error={errors.category} />
        <Field label="Valor pagado (COP)" help="Dinero pagado, en pesos sin decimales. Ejemplo: 120.000" value={amount} onChangeText={(t) => setAmount(t.replace(/[^\d.]/g, ""))} keyboardType="number-pad" error={errors.amount} testID="expense-amount" />
        {isFuel ? (
          <View>
            <Choice label="Combustible" options={FUEL_TYPES.map((f) => ({ value: f.value, label: f.label }))} value={fuelType} onChange={setFuelType} error={errors.fuelType} />
            <Field label="Cantidad" help="Galones o litros, tal como aparece en el recibo. Ejemplo: 8,5" value={quantity} onChangeText={setQuantity} keyboardType="decimal-pad" error={errors.quantity} testID="fuel-quantity" />
            <Choice label="Unidad" options={[{ value: "GAL" as const, label: "Galones" }, { value: "L" as const, label: "Litros" }]} value={unit} onChange={setUnit} />
            <Field label="Odómetro (km)" help="Lectura del tablero al tanquear. Sirve para calcular el rendimiento." value={odometer} onChangeText={(t) => setOdometer(t.replace(/\D/g, ""))} keyboardType="number-pad" error={errors.odometer} testID="fuel-odometer" />
            <Pressable accessibilityRole="checkbox" accessibilityState={{ checked: fullTank }} onPress={() => setFullTank((v) => !v)} style={{ minHeight: 48, justifyContent: "center" }}>
              <Text style={{ color: c.text, fontSize: 16 }}>{fullTank ? "☑" : "☐"} Tanque lleno</Text>
            </Pressable>
          </View>
        ) : null}
        <Field label="Proveedor (opcional)" help="Nombre de la estación, peaje o establecimiento." value={vendor} onChangeText={setVendor} />
        <View style={{ flexDirection: "row", alignItems: "center", marginTop: 4 }}>
          <Text style={{ color: c.text, fontWeight: "600", flex: 1 }}>{receipt ? "📎 Comprobante listo (se sube cuando haya señal)" : "Comprobante"}</Text>
          <HelpButton title="Comprobante" text="Foto de la factura o recibo. Algunas categorías lo exigen para aprobar el gasto. Se guarda en el teléfono y se envía automáticamente cuando hay conexión." />
        </View>
        <View style={{ flexDirection: "row", gap: 8 }}>
          <View style={{ flex: 1 }}>
            <Button label="📷 Tomar foto" kind="secondary" onPress={() => takePhoto("camera")} testID="receipt-camera" />
          </View>
          <View style={{ flex: 1 }}>
            <Button label="🖼 Galería" kind="secondary" onPress={() => takePhoto("library")} />
          </View>
        </View>
        {notice ? <Text style={{ color: c.warning }}>{notice}</Text> : null}
        <Button label="Guardar gasto" onPress={save} testID="expense-save" />
        <Button label="Cancelar" kind="secondary" onPress={onCancel} />
      </ScrollView>
    </Screen>
  );
}
