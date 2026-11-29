import { useState, type ReactNode } from "react";
import { Modal, Pressable, StyleSheet, Text, TextInput, View, type TextInputProps } from "react-native";

import { useTheme } from "./theme";

/** Botón de acción. Mínimo 48 dp de alto (docs/04-diseno.md). */
export function Button({ label, onPress, kind = "primary", disabled, testID }: { label: string; onPress: () => void; kind?: "primary" | "secondary"; disabled?: boolean; testID?: string }) {
  const { c, radius } = useTheme();
  const primary = kind === "primary";
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        {
          borderRadius: radius - 4,
          backgroundColor: primary ? (pressed ? c["primary-hover"] : c.primary) : c.surface,
          borderColor: primary ? "transparent" : c["border-control"],
          opacity: disabled ? 0.55 : 1,
        },
      ]}
    >
      <Text style={[styles.buttonText, { color: primary ? c["on-primary"] : c.text }]}>{label}</Text>
    </Pressable>
  );
}

/**
 * Ayuda contextual "?": abre una hoja inferior accesible (no depende de hover).
 * Se cierra con "Entendido", tocando fuera o con el botón atrás del sistema.
 */
export function HelpButton({ title, text }: { title: string; text: string }) {
  const { c } = useTheme();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`Ayuda: ${title}`}
        hitSlop={12}
        onPress={() => setOpen(true)}
        style={[styles.help, { borderColor: c.primary }]}
      >
        <Text style={{ color: c.primary, fontWeight: "700" }}>?</Text>
      </Pressable>
      <Modal visible={open} transparent animationType="slide" onRequestClose={() => setOpen(false)}>
        <Pressable accessibilityLabel="Cerrar ayuda" style={styles.backdrop} onPress={() => setOpen(false)} />
        <View accessibilityViewIsModal style={[styles.sheet, { backgroundColor: c.surface, borderColor: c.divider }]}>
          <Text accessibilityRole="header" style={[styles.sheetTitle, { color: c.text }]}>
            {title}
          </Text>
          <Text style={{ color: c.text, fontSize: 16, lineHeight: 23 }}>{text}</Text>
          <View style={{ height: 16 }} />
          <Button label="Entendido" onPress={() => setOpen(false)} />
        </View>
      </Modal>
    </>
  );
}

/** Campo con etiqueta visible, ayuda y error con texto (nunca solo color). */
export function Field({ label, help, error, ...input }: { label: string; help?: string; error?: string } & TextInputProps) {
  const { c, radius } = useTheme();
  return (
    <View style={{ marginBottom: 16 }}>
      <View style={styles.labelRow}>
        <Text style={[styles.label, { color: c.text }]}>{label}</Text>
        {help ? <HelpButton title={label} text={help} /> : null}
      </View>
      <TextInput
        accessibilityLabel={label}
        placeholderTextColor={c["text-muted"]}
        style={[styles.input, { borderRadius: radius - 4, borderColor: error ? c.error : c["border-control"], backgroundColor: c.surface, color: c.text }]}
        {...input}
      />
      {error ? (
        <Text accessibilityRole="alert" style={{ color: c.error, marginTop: 4, fontWeight: "600" }}>
          Error: {error}
        </Text>
      ) : null}
    </View>
  );
}

/** Selector de opciones como botones grandes (sin listas desplegables pequeñas). */
export function Choice<T extends string>({ label, help, options, value, onChange, error }: { label: string; help?: string; options: { value: T; label: string }[]; value: T | null; onChange: (v: T) => void; error?: string }) {
  const { c, radius } = useTheme();
  return (
    <View style={{ marginBottom: 16 }} accessibilityRole="radiogroup" accessibilityLabel={label}>
      <View style={styles.labelRow}>
        <Text style={[styles.label, { color: c.text }]}>{label}</Text>
        {help ? <HelpButton title={label} text={help} /> : null}
      </View>
      <View style={styles.chips}>
        {options.map((o) => {
          const selected = o.value === value;
          return (
            <Pressable
              key={o.value}
              accessibilityRole="radio"
              accessibilityState={{ selected }}
              onPress={() => onChange(o.value)}
              style={[styles.chip, { borderRadius: radius - 4, borderColor: selected ? c.primary : c["border-control"], backgroundColor: selected ? c["primary-tint"] : c.surface }]}
            >
              <Text style={{ color: c.text, fontWeight: selected ? "700" : "400" }}>{selected ? `✓ ${o.label}` : o.label}</Text>
            </Pressable>
          );
        })}
      </View>
      {error ? <Text style={{ color: c.error, fontWeight: "600" }}>Error: {error}</Text> : null}
    </View>
  );
}

export function Card({ children }: { children: ReactNode }) {
  const { c, radius } = useTheme();
  return <View style={[styles.card, { backgroundColor: c.surface, borderColor: c.divider, borderRadius: radius }]}>{children}</View>;
}

export function Screen({ title, children }: { title: string; children: ReactNode }) {
  const { c } = useTheme();
  return (
    <View style={{ flex: 1, backgroundColor: c.bg, padding: 16 }}>
      <Text accessibilityRole="header" style={[styles.title, { color: c.text }]}>
        {title}
      </Text>
      {children}
    </View>
  );
}

const styles = StyleSheet.create({
  button: { minHeight: 48, paddingHorizontal: 16, alignItems: "center", justifyContent: "center", borderWidth: 1, marginVertical: 4 },
  buttonText: { fontSize: 16, fontWeight: "700" },
  help: { width: 28, height: 28, borderRadius: 14, borderWidth: 1, alignItems: "center", justifyContent: "center", marginLeft: 8 },
  backdrop: { flex: 1, backgroundColor: "rgba(0,0,0,0.4)" },
  sheet: { padding: 20, borderTopLeftRadius: 18, borderTopRightRadius: 18, borderWidth: 1 },
  sheetTitle: { fontSize: 18, fontWeight: "700", marginBottom: 8 },
  labelRow: { flexDirection: "row", alignItems: "center", marginBottom: 6 },
  label: { fontSize: 16, fontWeight: "600" },
  input: { minHeight: 48, borderWidth: 1, paddingHorizontal: 12, fontSize: 16 },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: { minHeight: 48, paddingHorizontal: 14, justifyContent: "center", borderWidth: 1 },
  card: { borderWidth: 1, padding: 16, marginBottom: 12 },
  title: { fontSize: 24, fontWeight: "700", marginBottom: 12 },
});
