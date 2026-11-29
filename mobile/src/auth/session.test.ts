import { HttpClient } from "../api/http";
import { ApiError } from "../api/types";
import { Session, type KeyValueStore } from "./session";

class MemoryStore implements KeyValueStore {
  data = new Map<string, string>();
  async getItemAsync(k: string) {
    return this.data.get(k) ?? null;
  }
  async setItemAsync(k: string, v: string) {
    this.data.set(k, v);
  }
  async deleteItemAsync(k: string) {
    this.data.delete(k);
  }
}

const user = { id: "u1", email: "conductor@empresa-ficticia.test", full_name: "Conductor Ficticio" };
const t0 = new Date("2026-11-29T12:00:00Z");

test("primer inicio sin red no es posible (no hay sesión previa)", async () => {
  const s = new Session(new MemoryStore());
  expect(await s.canUnlockOffline(t0)).toBe(false);
});

test("acceso sin conexión dentro de 72 h y bloqueado después", async () => {
  const s = new Session(new MemoryStore());
  await s.save("a", "r");
  await s.markOnlineLogin(user, t0);
  expect(await s.canUnlockOffline(new Date(t0.getTime() + 71 * 3600_000))).toBe(true);
  expect(await s.canUnlockOffline(new Date(t0.getTime() + 73 * 3600_000))).toBe(false);
});

test("la ventana es configurable por la empresa", async () => {
  const s = new Session(new MemoryStore());
  await s.save("a", "r");
  await s.markOnlineLogin(user, t0);
  await s.setOfflineHours(24);
  expect(await s.canUnlockOffline(new Date(t0.getTime() + 30 * 3600_000))).toBe(false);
});

test("reloj atrasado antes del último inicio no habilita acceso", async () => {
  const s = new Session(new MemoryStore());
  await s.save("a", "r");
  await s.markOnlineLogin(user, t0);
  expect(await s.canUnlockOffline(new Date(t0.getTime() - 3600_000))).toBe(false);
});

test("cerrar sesión borra tokens pero no el identificador del dispositivo", async () => {
  const store = new MemoryStore();
  const s = new Session(store);
  await s.save("a", "r");
  const dev = await s.deviceId(() => "dev-1");
  await s.logout();
  expect(await s.getRefresh()).toBeNull();
  expect(await s.deviceId(() => "otro")).toBe(dev);
});

function fakeFetch(responses: { status: number; body?: unknown; headers?: Record<string, string> }[], calls: { url: string; headers: Record<string, string> }[]) {
  return async (url: string, init?: RequestInit) => {
    calls.push({ url, headers: (init?.headers ?? {}) as Record<string, string> });
    const r = responses.shift()!;
    return new Response(r.body === undefined ? "" : JSON.stringify(r.body), { status: r.status, headers: r.headers });
  };
}

test("401 refresca una sola vez y repite con el token nuevo y la empresa activa", async () => {
  const s = new Session(new MemoryStore());
  await s.save("viejo", "refresh-1");
  const calls: { url: string; headers: Record<string, string> }[] = [];
  const http = new HttpClient("http://api.test/api/v1", s, () => "tenant-1", fakeFetch(
    [
      { status: 401, body: { code: "token_not_valid", title: "Expirado" } },
      { status: 200, body: { access: "nuevo", refresh: "refresh-2" } },
      { status: 200, body: { changes: [], cursor: "c", has_more: false, entitlements: null } },
    ],
    calls,
  ));
  await http.pull(null);
  expect(calls).toHaveLength(3);
  expect(calls[2].headers.Authorization).toBe("Bearer nuevo");
  expect(calls[2].headers["X-Tenant-ID"]).toBe("tenant-1");
  expect(await s.getRefresh()).toBe("refresh-2");
});

test("si el refresh falla, se propaga el 401 (no hay bucle)", async () => {
  const s = new Session(new MemoryStore());
  await s.save("viejo", "refresh-1");
  const calls: { url: string; headers: Record<string, string> }[] = [];
  const http = new HttpClient("http://api.test/api/v1", s, () => "t", fakeFetch(
    [
      { status: 401, body: { code: "token_not_valid", title: "Expirado" } },
      { status: 401, body: { code: "token_not_valid", title: "Expirado" } },
    ],
    calls,
  ));
  await expect(http.pull(null)).rejects.toMatchObject({ status: 401 });
  expect(calls).toHaveLength(2);
});

test("429 expone Retry-After y la red caída es status 0", async () => {
  const s = new Session(new MemoryStore());
  const calls: { url: string; headers: Record<string, string> }[] = [];
  const http = new HttpClient("http://api.test/api/v1", s, () => "t", fakeFetch([{ status: 429, body: { code: "throttled", title: "Espera" }, headers: { "Retry-After": "30" } }], calls));
  await expect(http.pull(null)).rejects.toMatchObject({ status: 429, retryAfterSeconds: 30 });
  const offline = new HttpClient("http://api.test/api/v1", s, () => "t", async () => {
    throw new TypeError("Network request failed");
  });
  const err = await offline.pull(null).catch((e) => e);
  expect(err).toBeInstanceOf(ApiError);
  expect(err.status).toBe(0);
});
