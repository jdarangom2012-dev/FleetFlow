import { useState } from "react";
import { Image, Pressable, ScrollView, Text, View } from "react-native";

import { Button, Field, Screen } from "../../ui/components";
import { useTheme } from "../../ui/theme";

export function LoginScreen({ onSubmit, error, busy }: { onSubmit: (email: string, password: string) => void; error?: string | null; busy?: boolean }) {
  const { c } = useTheme();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  return (
    <ScrollView style={{ flex: 1, backgroundColor: c.bg }} contentContainerStyle={{ padding: 24, paddingTop: 64 }}>
      <Text accessibilityRole="header" style={{ color: c.text, fontSize: 28, fontWeight: "700", marginBottom: 4 }}>
        FleetFlow AI
      </Text>
      <Text style={{ color: c["text-muted"], marginBottom: 24 }}>Ingresa con el usuario y la contraseña que te envió tu empresa. La primera vez necesitas conexión.</Text>
      {error ? (
        <Text accessibilityRole="alert" style={{ color: c.error, fontWeight: "600", marginBottom: 12 }}>
          Error: {error}
        </Text>
      ) : null}
      <Field label="Usuario o correo" help="El usuario que te envió tu empresa (por ejemplo, por WhatsApp), o tu correo." value={email} onChangeText={setEmail} autoCapitalize="none" autoCorrect={false} autoComplete="username" testID="login-email" />
      <Field label="Contraseña" help="Si la olvidaste, recupérala desde el panel web o pide ayuda al administrador." value={password} onChangeText={setPassword} secureTextEntry={!show} autoComplete="password" testID="login-password" />
      <Pressable accessibilityRole="button" onPress={() => setShow((v) => !v)} style={{ minHeight: 44, justifyContent: "center" }}>
        <Text style={{ color: c.primary, fontWeight: "600" }}>{show ? "Ocultar contraseña" : "Mostrar contraseña"}</Text>
      </Pressable>
      <Button label={busy ? "Ingresando…" : "Ingresar"} disabled={busy || !email || !password} onPress={() => onSubmit(email.trim(), password)} testID="login-submit" />
      <Text style={{ color: c["text-muted"], marginTop: 16 }}>¿No tienes cuenta? Pídela al administrador de tu empresa. No existe registro público.</Text>
    </ScrollView>
  );
}

/** Primer ingreso con la contraseña temporal que le envió la empresa: crea la suya sin salir de la app. */
export function NewPasswordScreen({ onSubmit, onCancel, error, busy }: { onSubmit: (password: string) => void; onCancel: () => void; error?: string | null; busy?: boolean }) {
  const { c } = useTheme();
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [show, setShow] = useState(false);
  const tooShort = password.length > 0 && password.length < 12;
  const mismatch = again.length > 0 && again !== password;
  return (
    <ScrollView style={{ flex: 1, backgroundColor: c.bg }} contentContainerStyle={{ padding: 24, paddingTop: 64 }}>
      <Text accessibilityRole="header" style={{ color: c.text, fontSize: 24, fontWeight: "700", marginBottom: 4 }}>
        Crea tu contraseña
      </Text>
      <Text style={{ color: c["text-muted"], marginBottom: 24 }}>Entraste con una contraseña temporal. Crea una propia que solo tú conozcas; la temporal deja de servir.</Text>
      {error ? (
        <Text accessibilityRole="alert" style={{ color: c.error, fontWeight: "600", marginBottom: 12 }}>
          Error: {error}
        </Text>
      ) : null}
      <Field label="Nueva contraseña" help="Mínimo 12 caracteres. Puede ser una frase, por ejemplo: mi-bus-azul-de-buga." value={password} onChangeText={setPassword} secureTextEntry={!show} autoCapitalize="none" autoComplete="new-password" error={tooShort ? "Mínimo 12 caracteres." : undefined} testID="new-password" />
      <Field label="Repítela" value={again} onChangeText={setAgain} secureTextEntry={!show} autoCapitalize="none" autoComplete="new-password" error={mismatch ? "No coinciden." : undefined} testID="new-password-again" />
      <Pressable accessibilityRole="button" onPress={() => setShow((v) => !v)} style={{ minHeight: 44, justifyContent: "center" }}>
        <Text style={{ color: c.primary, fontWeight: "600" }}>{show ? "Ocultar contraseña" : "Mostrar contraseña"}</Text>
      </Pressable>
      <Button label={busy ? "Guardando…" : "Guardar y entrar"} disabled={busy || password.length < 12 || again !== password} onPress={() => onSubmit(password)} testID="new-password-submit" />
      <Button label="Volver" kind="secondary" onPress={onCancel} />
    </ScrollView>
  );
}

export function MfaScreen({ onSubmit, error }: { onSubmit: (code: string) => void; error?: string | null }) {
  const [code, setCode] = useState("");
  return (
    <Screen title="Verificación en dos pasos">
      <Field label="Código de 6 dígitos" help="Ábrelo en tu app autenticadora (por ejemplo, Google Authenticator)." value={code} onChangeText={(t) => setCode(t.replace(/\D/g, "").slice(0, 6))} keyboardType="number-pad" error={error ?? undefined} />
      <Button label="Verificar" disabled={code.length !== 6} onPress={() => onSubmit(code)} />
    </Screen>
  );
}

export function TenantSelect({ tenants, onSelect }: { tenants: { tenant_id: string; name: string; roles: string[] }[]; onSelect: (id: string) => void }) {
  const { c } = useTheme();
  return (
    <Screen title="Elige la empresa">
      <Text style={{ color: c["text-muted"], marginBottom: 12 }}>Los datos de cada empresa se guardan por separado en el teléfono.</Text>
      {tenants.length === 0 ? <Text style={{ color: c.warning }}>Tu cuenta no pertenece a ninguna empresa activa. Pide una invitación.</Text> : null}
      {tenants.map((t) => (
        <View key={t.tenant_id}>
          <Button label={`${t.name}`} kind="secondary" onPress={() => onSelect(t.tenant_id)} />
        </View>
      ))}
    </Screen>
  );
}

export function SplashLogo() {
  return <Image accessibilityLabel="FleetFlow AI" source={require("../../../assets/icon.png")} style={{ width: 96, height: 96 }} />;
}
