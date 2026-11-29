/**
 * Sesión del dispositivo (ADR-005). Tokens SOLO en SecureStore, nunca en SQLite.
 * - Primer inicio de sesión: requiere red.
 * - Sin conexión: solo si hubo un inicio en línea dentro de la ventana configurada (propuesta 72 h).
 * - Cerrar sesión revoca el refresh pero NO borra la base local ni los pendientes.
 */
import type { TokenStore } from "../api/http";

export interface KeyValueStore {
  getItemAsync(key: string): Promise<string | null>;
  setItemAsync(key: string, value: string): Promise<void>;
  deleteItemAsync(key: string): Promise<void>;
}

export const DEFAULT_OFFLINE_HOURS = 72;

const K = {
  access: "ff_access",
  refresh: "ff_refresh",
  user: "ff_user",
  tenant: "ff_tenant",
  lastOnline: "ff_last_online_auth",
  offlineHours: "ff_offline_hours",
  device: "ff_device_id",
};

export interface StoredUser {
  id: string;
  email: string;
  full_name: string;
}

export class Session implements TokenStore {
  constructor(private store: KeyValueStore) {}

  getAccess() {
    return this.store.getItemAsync(K.access);
  }

  getRefresh() {
    return this.store.getItemAsync(K.refresh);
  }

  async save(access: string, refresh: string) {
    await this.store.setItemAsync(K.access, access);
    await this.store.setItemAsync(K.refresh, refresh);
  }

  async clear() {
    await this.store.deleteItemAsync(K.access);
    await this.store.deleteItemAsync(K.refresh);
  }

  /** Registra un inicio de sesión EN LÍNEA exitoso (habilita la ventana sin conexión). */
  async markOnlineLogin(user: StoredUser, now: Date) {
    await this.store.setItemAsync(K.user, JSON.stringify(user));
    await this.store.setItemAsync(K.lastOnline, now.toISOString());
  }

  async user(): Promise<StoredUser | null> {
    const raw = await this.store.getItemAsync(K.user);
    return raw ? (JSON.parse(raw) as StoredUser) : null;
  }

  async setTenant(tenantId: string) {
    await this.store.setItemAsync(K.tenant, tenantId);
  }

  getTenant() {
    return this.store.getItemAsync(K.tenant);
  }

  async setOfflineHours(hours: number) {
    await this.store.setItemAsync(K.offlineHours, String(hours));
  }

  /** ¿Puede entrar sin conexión? Solo con sesión previa en línea y dentro de la ventana. */
  async canUnlockOffline(now: Date): Promise<boolean> {
    const [last, hoursRaw, refresh] = await Promise.all([
      this.store.getItemAsync(K.lastOnline),
      this.store.getItemAsync(K.offlineHours),
      this.store.getItemAsync(K.refresh),
    ]);
    if (!last || !refresh) return false;
    const hours = Number(hoursRaw ?? DEFAULT_OFFLINE_HOURS) || DEFAULT_OFFLINE_HOURS;
    const elapsed = now.getTime() - new Date(last).getTime();
    return elapsed >= 0 && elapsed <= hours * 3600_000;
  }

  /** Identificador estable del dispositivo (no es un dato personal). */
  async deviceId(newId: () => string): Promise<string> {
    const existing = await this.store.getItemAsync(K.device);
    if (existing) return existing;
    const id = newId();
    await this.store.setItemAsync(K.device, id);
    return id;
  }

  /** Cierra sesión: borra tokens; la base local y el outbox se conservan para la próxima sesión. */
  async logout() {
    await this.clear();
    await this.store.deleteItemAsync(K.lastOnline);
  }
}
