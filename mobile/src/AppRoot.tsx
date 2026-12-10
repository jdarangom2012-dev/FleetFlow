import NetInfo from "@react-native-community/netinfo";
import Constants from "expo-constants";
import * as Device from "expo-device";
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppState, Linking, Platform, Pressable, SafeAreaView, StatusBar as RNStatusBar, Text, View } from "react-native";

import { http, newId, session, setActiveTenant } from "./appContext";
import { ApiError, type Entitlements } from "./api/types";
import type { StoredUser } from "./auth/session";
import { openEncryptedDb } from "./db/expoDb";
import type { SqlDb } from "./db/types";
import { LoginScreen, MfaScreen, NewPasswordScreen, TenantSelect } from "./features/auth/screens";
import { captureReceipt } from "./features/expenses/receipts";
import { receiptsNeedingAttention } from "./features/expenses/repository";
import { ExpenseForm, ExpensesScreen } from "./features/expenses/screens";
import { getDraft, removeDraft } from "./features/ai/drafts";
import { deleteDraftFile } from "./features/ai/files";
import { ScanScreen } from "./features/ai/screens";
import { VoiceTab } from "./features/ai/VoiceTab";
import { alertDays, docState, emergencyContact, listDocuments } from "./features/documents/repository";
import { DocumentsScreen, EmergencyCard } from "./features/documents/screens";
import { HomeScreen, MoreScreen } from "./features/home/screens";
import { IncidentForm } from "./features/incidents/IncidentForm";
import { IncidentList } from "./features/incidents/IncidentList";
import { listIncidents, photoProblems } from "./features/incidents/repository";
import { InspectionForm, ServiceDetail, ServicesList } from "./features/services/screens";
import { hasModule } from "./features/entitlements";
import { permissionState, requestPermission, setTrackingDb, startTracking, stopTracking } from "./features/tracking/native";
import { activeServiceId, gpsStatus, hasConsent, setConsent } from "./features/tracking/queue";
import { TrackingCard, type TrackingState } from "./features/tracking/TrackingCard";
import { SyncCenter } from "./features/sync/SyncCenter";
import { SyncEngine, type SyncStatus } from "./sync/engine";
import { listForReview } from "./sync/outbox";
import { SyncBar } from "./ui/SyncBar";
import { screenKey } from "./ui/screenKey";
import { useTheme } from "./ui/theme";

type Tenant = { tenant_id: string; name: string; roles: string[]; entitlements: Entitlements | null };
type Stage = "boot" | "login" | "new-password" | "mfa" | "tenant" | "main";

type Tab = "home" | "services" | "service" | "inspection" | "expenses" | "new-expense" | "incidents" | "sync" | "more" | "new-incident" | "documents" | "scan" | "voice";

export function AppRoot() {
  const theme = useTheme();
  const [stage, setStage] = useState<Stage>("boot");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [changeToken, setChangeToken] = useState<string | null>(null);
  const [user, setUser] = useState<StoredUser | null>(null);
  const [tenants, setTenants] = useState<Tenant[]>([]);
  const [tenantName, setTenantName] = useState("");
  const [db, setDb] = useState<SqlDb | null>(null);
  const [engine, setEngine] = useState<SyncEngine | null>(null);
  const [status, setStatus] = useState<SyncStatus | null>(null);
  const [tab, setTab] = useState<Tab>("home");
  const [tick, setTick] = useState(0);
  const [serviceId, setServiceId] = useState<string | null>(null);
  const [draftId, setDraftId] = useState<string | null>(null);
  const [tracking, setTracking] = useState<TrackingState>("off");
  const online = useRef(true);

  /** Abre la base cifrada de (usuario, empresa) y arranca el motor. Funciona sin conexión. */
  const enterTenant = useCallback(
    async (u: StoredUser, tenantId: string, name: string) => {
      setActiveTenant(tenantId);
      await session.setTenant(tenantId);
      setTenantName(name);
      const database = await openEncryptedDb(u.id, tenantId);
      const deviceId = await session.deviceId(newId);
      const eng = new SyncEngine({ db: database, api: http, deviceId, isOnline: () => online.current });
      eng.subscribe((s) => {
        setStatus(s);
        setTick((t) => t + 1);
      });
      setTrackingDb(database);
      setDb(database);
      setEngine(eng);
      setStage("main");
      http
        .registerDevice({ id: deviceId, platform: Platform.OS, app_version: Constants.expoConfig?.version ?? "0", model_name: Device.modelName ?? "" })
        .then(() => eng.sync())
        .catch(() => eng.sync());
    },
    [],
  );

  // Arranque: acceso sin conexión solo con sesión previa en línea dentro de la ventana (72 h).
  useEffect(() => {
    (async () => {
      const [u, t] = await Promise.all([session.user(), session.getTenant()]);
      if (u && t && (await session.canUnlockOffline(new Date()))) {
        setUser(u);
        await enterTenant(u, t, "");
      } else setStage("login");
    })();
  }, [enterTenant]);

  // Disparadores: recuperar red, volver a primer plano y cada 60 s.
  useEffect(() => {
    if (!engine) return;
    const unsubNet = NetInfo.addEventListener((s) => {
      const was = online.current;
      online.current = !!s.isConnected && s.isInternetReachable !== false;
      if (!was && online.current) engine.syncNow();
    });
    const sub = AppState.addEventListener("change", (s) => s === "active" && engine.sync());
    const timer = setInterval(() => engine.sync(), 60_000);
    return () => {
      unsubNet();
      sub.remove();
      clearInterval(timer);
    };
  }, [engine]);

  // Ubicación: se enciende y apaga sola según el servicio en curso, el plan y el consentimiento.
  const refreshTracking = useCallback(async () => {
    if (!db || !engine) return;
    try {
      const wanted = activeServiceId(db) !== null && hasModule(engine.entitlements(), "GPS", new Date());
      if (!wanted) {
        setTracking("off");
        await stopTracking();
        return;
      }
      if (!hasConsent(db)) {
        setTracking("needs_consent");
        return;
      }
      const p = await permissionState();
      if (p !== "granted") {
        setTracking(p);
        return;
      }
      if (AppState.currentState === "active") await startTracking(); // Android exige iniciarla con la app abierta
      setTracking("on");
    } catch (e) {
      console.warn("Ubicación", e instanceof Error ? e.message : String(e));
      setTracking("error");
    }
  }, [db, engine]);

  useEffect(() => {
    refreshTracking();
  }, [refreshTracking, tick]);

  const onTrackingAction = async () => {
    if (!db) return;
    if (tracking === "blocked") {
      await Linking.openSettings();
      return;
    }
    setConsent(db, true);
    const p = await requestPermission();
    if (p !== "granted") setTracking(p);
    else await refreshTracking();
  };

  const afterTokens = async (tokens: { access: string; refresh: string }) => {
    await session.save(tokens.access, tokens.refresh);
    const me = await http.request<StoredUser>("GET", "/me");
    await session.markOnlineLogin(me, new Date());
    setUser(me);
    const list = await http.request<Tenant[]>("GET", "/me/tenants");
    setTenants(list);
    if (list.length === 1) await enterTenant(me, list[0].tenant_id, list[0].name);
    else setStage("tenant");
  };

  const login = async (email: string, password: string) => {
    setBusy(true);
    setError(null);
    try {
      const r = await http.request<{ access?: string; refresh?: string; mfa_required?: boolean; mfa_token?: string }>("POST", "/auth/login", { email, password }, { auth: false });
      if (r.mfa_required && r.mfa_token) {
        setMfaToken(r.mfa_token);
        setStage("mfa");
      } else await afterTokens(r as { access: string; refresh: string });
    } catch (e) {
      if (e instanceof ApiError && e.code === "password_change_required" && typeof e.body.change_token === "string") {
        setChangeToken(e.body.change_token);
        setStage("new-password");
        return;
      }
      setError(e instanceof ApiError ? (e.status === 0 ? "Sin conexión. El primer ingreso necesita internet." : e.message) : "No se pudo ingresar.");
    } finally {
      setBusy(false);
    }
  };

  /** Primer ingreso: cambia la contraseña temporal por la propia y sigue al inicio (o a la verificación en dos pasos). */
  const setOwnPassword = async (password: string) => {
    setBusy(true);
    setError(null);
    try {
      const r = await http.request<{ access?: string; refresh?: string; mfa_required?: boolean; mfa_token?: string }>("POST", "/auth/password/temporary", { change_token: changeToken, new_password: password }, { auth: false });
      setChangeToken(null);
      if (r.mfa_required && r.mfa_token) {
        setMfaToken(r.mfa_token);
        setStage("mfa");
      } else await afterTokens(r as { access: string; refresh: string });
    } catch (e) {
      if (e instanceof ApiError && e.code === "change_token_invalid") {
        setChangeToken(null);
        setStage("login");
      }
      setError(e instanceof ApiError ? (e.status === 0 ? "Sin conexión. Inténtalo cuando tengas internet." : e.message) : "No se pudo guardar.");
    } finally {
      setBusy(false);
    }
  };

  const verifyMfa = async (code: string) => {
    try {
      const r = await http.request<{ access: string; refresh: string }>("POST", "/auth/mfa/verify", { mfa_token: mfaToken, code }, { auth: false });
      await afterTokens(r);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Código no válido.");
    }
  };

  const logout = async () => {
    const refresh = await session.getRefresh();
    if (refresh) http.request("POST", "/auth/logout", { refresh }).catch(() => undefined);
    await stopTracking().catch(() => undefined); // primero se apaga el GPS: sin sesión no se captura nada
    setTracking("off");
    setTrackingDb(null);
    await session.logout(); // la base local y los pendientes se conservan
    db?.close();
    setDb(null);
    setEngine(null);
    setStage("login");
  };

  const { c } = theme;
  if (stage === "boot") return <View style={{ flex: 1, backgroundColor: c.bg }} />;
  if (stage === "login") return <LoginScreen onSubmit={login} error={error} busy={busy} />;
  if (stage === "new-password")
    return (
      <NewPasswordScreen
        onSubmit={setOwnPassword}
        onCancel={() => {
          setChangeToken(null);
          setError(null);
          setStage("login");
        }}
        error={error}
        busy={busy}
      />
    );
  if (stage === "mfa") return <MfaScreen onSubmit={verifyMfa} error={error} />;
  if (stage === "tenant") return <TenantSelect tenants={tenants} onSelect={(id) => enterTenant(user!, id, tenants.find((t) => t.tenant_id === id)?.name ?? "")} />;
  if (!db || !engine || !status) return <View style={{ flex: 1, backgroundColor: c.bg }} />;

  const tabs: { key: Tab; label: string }[] = [
    { key: "home", label: "Inicio" },
    { key: "services", label: "Servicios" },
    { key: "expenses", label: "Gastos" },
    { key: "incidents", label: "Novedades" },
    { key: "sync", label: "Sincronizar" },
    { key: "more", label: "Más" },
  ];
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: c.bg, paddingTop: Platform.OS === "android" ? (RNStatusBar.currentHeight ?? 0) : 0 }}>
      <StatusBar style={theme.scheme === "dark" ? "light" : "dark"} />
      <SyncBar status={status} onPress={() => setTab("sync")} />
      {/* Las listas se refrescan con cada sincronización; los formularios NO se vuelven a montar
          (volver de la cámara o la galería dispara una sincronización y borraría lo escrito). */}
      <View style={{ flex: 1 }} key={screenKey(tab, tick, serviceId)}>
        {tab === "home" && <HomeScreen userName={user?.full_name || user?.email || ""} tenantName={tenantName} entitlements={engine.entitlements()} onReport={() => setTab("new-incident")} />}
        {tab === "services" && (
          <ServicesList
            db={db}
            onOpen={(id) => {
              setServiceId(id);
              setTab("service");
            }}
          />
        )}
        {tab === "service" && serviceId && (
          <ServiceDetail
            db={db}
            id={serviceId}
            newId={newId}
            tracking={<TrackingCard state={tracking} onPress={onTrackingAction} />}
            onBack={() => setTab("services")}
            onInspect={() => setTab("inspection")}
            onChanged={() => {
              setTick((t) => t + 1);
              engine.sync();
            }}
          />
        )}
        {tab === "inspection" && serviceId && (
          <InspectionForm
            db={db}
            serviceId={serviceId}
            newId={newId}
            onCancel={() => setTab("service")}
            onDone={() => {
              setTab("service");
              engine.sync();
            }}
          />
        )}
        {tab === "expenses" && (
          <ExpensesScreen
            db={db}
            entitlements={engine.entitlements()}
            onNew={() => {
              setDraftId(null);
              setTab("new-expense");
            }}
            onVoice={() => setTab("voice")}
            onScan={() => setTab("scan")}
            onReview={(d) => {
              setDraftId(d.id);
              setTab("new-expense");
            }}
            onDiscard={(d) => {
              removeDraft(db, d.id);
              deleteDraftFile(d);
              setTick((t) => t + 1);
              if (d.status !== "pending") http.discardDraft(d.id).catch(() => undefined); // si falla, vence solo a los 30 días
            }}
          />
        )}
        {tab === "voice" && (
          <VoiceTab
            db={db}
            newId={newId}
            onCancel={() => setTab("expenses")}
            onSaved={() => {
              setTab("expenses");
              for (const ms of [0, 5000, 15000, 30000]) setTimeout(() => engine.sync(), ms);
            }}
          />
        )}
        {tab === "scan" && (
          <ScanScreen
            db={db}
            newId={newId}
            capture={captureReceipt}
            onCancel={() => setTab("expenses")}
            onSaved={() => {
              setTab("expenses");
              for (const ms of [0, 5000, 15000, 30000]) setTimeout(() => engine.sync(), ms); // la propuesta tarda unos segundos
            }}
          />
        )}
        {tab === "new-expense" && (
          <ExpenseForm
            db={db}
            draft={draftId ? getDraft(db, draftId) : undefined}
            onDraftUsed={deleteDraftFile}
            newId={newId}
            capture={captureReceipt}
            onCancel={() => setTab("expenses")}
            onSaved={() => {
              setTab("expenses");
              engine.sync();
            }}
          />
        )}
        {tab === "incidents" && <IncidentList items={listIncidents(db)} onNew={() => setTab("new-incident")} />}
        {tab === "new-incident" && (
          <IncidentForm
            db={db}
            newId={newId}
            capture={captureReceipt}
            onCancel={() => setTab("incidents")}
            onSaved={() => {
              setTab("incidents");
              engine.sync();
            }}
          />
        )}
        {tab === "sync" && <SyncCenter status={status} review={listForReview(db)} receipts={receiptsNeedingAttention(db)} photos={photoProblems(db)} gps={gpsStatus(db)} onSyncNow={() => engine.syncNow()} />}
        {tab === "more" && <MoreScreen mode={theme.mode} onMode={theme.setMode} onLogout={logout} email={user?.email ?? ""}
            onDocuments={() => setTab("documents")}
            docAlerts={listDocuments(db).filter((d) => docState(d.expires_at, new Date(), alertDays(db)).level !== "ok").length}
            emergency={<EmergencyCard contact={emergencyContact(db)} />}
          />}
        {tab === "documents" && <DocumentsScreen items={listDocuments(db)} maxDays={alertDays(db)} onBack={() => setTab("more")} />}
      </View>
      <View accessibilityRole="tablist" style={{ flexDirection: "row", borderTopWidth: 1, borderColor: c.divider, backgroundColor: c.surface, paddingBottom: Platform.OS === "android" ? 16 : 0 }}>
        {tabs.map((t) => {
          const active = tab === t.key;
          return (
            <Pressable key={t.key} accessibilityRole="tab" accessibilityState={{ selected: active }} onPress={() => setTab(t.key)} style={{ flex: 1, minHeight: 56, alignItems: "center", justifyContent: "center" }}>
              <Text numberOfLines={1} adjustsFontSizeToFit minimumFontScale={0.8} style={{ fontSize: 12, paddingHorizontal: 2, color: active ? c.primary : c["text-muted"], fontWeight: active ? "700" : "500" }}>{t.label}</Text>
            </Pressable>
          );
        })}
      </View>
    </SafeAreaView>
  );
}
