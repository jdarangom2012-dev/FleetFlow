/**
 * Captura nativa. Android: servicio en primer plano con notificación visible, iniciado con la app abierta;
 * por eso basta el permiso «mientras se usa la app» y no se pide ubicación permanente.
 * La tarea debe definirse al cargar el módulo (index.ts) para que exista también sin interfaz.
 */
import NetInfo from "@react-native-community/netinfo";
import * as Location from "expo-location";
import * as TaskManager from "expo-task-manager";
import { PermissionsAndroid, Platform } from "react-native";

import { http, newId, session, setActiveTenant } from "../../appContext";
import { openEncryptedDb } from "../../db/expoDb";
import type { SqlDb } from "../../db/types";
import { activeServiceId, hasConsent, record, uploadGps, type RawLocation } from "./queue";

export const TASK = "fleetflow-ubicacion";
const UPLOAD_EVERY_MS = 60_000;
let current: SqlDb | null = null;
let lastUpload = 0;

/** La interfaz registra su base abierta; al cerrar sesión la retira. */
export function setTrackingDb(db: SqlDb | null): void {
  current = db;
}

async function trackingDb(): Promise<SqlDb | null> {
  if (current) return current;
  const [user, tenant, refresh] = await Promise.all([session.user(), session.getTenant(), session.getRefresh()]);
  if (!user || !tenant || !refresh) return null;
  setActiveTenant(tenant);
  const db = await openEncryptedDb(user.id, tenant);
  current ??= db;
  return current;
}

TaskManager.defineTask(TASK, async ({ data, error }) => {
  if (error) return;
  try {
    const db = await trackingDb();
    if (!db || !activeServiceId(db) || !hasConsent(db)) {
      await stopTracking();
      return;
    }
    record(db, (data as { locations?: RawLocation[] })?.locations ?? [], { newId });
    if (Date.now() - lastUpload < UPLOAD_EVERY_MS) return;
    lastUpload = Date.now();
    const net = await NetInfo.fetch();
    if (net.isConnected) await uploadGps(db, http, await session.deviceId(newId));
  } catch (e) {
    console.warn("Ubicación", e instanceof Error ? e.message : String(e)); // se reintenta con la siguiente posición
  }
});

export type PermissionState = "granted" | "denied" | "blocked" | "services_off";

export async function requestPermission(): Promise<PermissionState> {
  // Android 13+: sin este permiso la notificación no se ve. Si lo niegan, la ubicación funciona igual.
  if (Platform.OS === "android" && Number(Platform.Version) >= 33) {
    await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS).catch(() => undefined);
  }
  const p = await Location.requestForegroundPermissionsAsync();
  if (!p.granted) return p.canAskAgain ? "denied" : "blocked";
  return (await Location.hasServicesEnabledAsync()) ? "granted" : "services_off";
}

export async function permissionState(): Promise<PermissionState> {
  const p = await Location.getForegroundPermissionsAsync();
  if (!p.granted) return p.canAskAgain ? "denied" : "blocked";
  return (await Location.hasServicesEnabledAsync()) ? "granted" : "services_off";
}

export async function startTracking(): Promise<void> {
  if (await Location.hasStartedLocationUpdatesAsync(TASK)) return;
  await Location.startLocationUpdatesAsync(TASK, {
    accuracy: Location.Accuracy.High,
    timeInterval: 15_000,
    distanceInterval: 0,
    pausesUpdatesAutomatically: false,
    activityType: Location.ActivityType.AutomotiveNavigation,
    showsBackgroundLocationIndicator: true,
    foregroundService: {
      notificationTitle: "FleetFlow: ubicación activa",
      notificationBody: "Tu empresa ve tu posición solo durante el servicio.",
      notificationColor: "#087F5B",
      killServiceOnDestroy: false,
    },
  });
}

export async function stopTracking(): Promise<void> {
  if (await Location.hasStartedLocationUpdatesAsync(TASK)) await Location.stopLocationUpdatesAsync(TASK);
}
