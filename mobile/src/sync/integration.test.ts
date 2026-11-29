/**
 * @jest-environment node
 */
/**
 * Integración REAL app ↔ backend: motor de la app + cliente HTTP + SQLite contra el servidor Django.
 * Se ejecuta solo con FF_API_URL definido y datos ficticios de `manage.py datos_demo`:
 *   $env:FF_API_URL="http://127.0.0.1:8010/api/v1"; npx jest src/sync/integration
 */
import { readFileSync } from "node:fs";
import { request as httpRequest } from "node:http";
import { randomUUID } from "node:crypto";
import path from "node:path";

import { HttpClient, type TokenStore } from "../api/http";
import { openNodeDb } from "../db/nodeDb";
import { createIncident, listIncidents } from "../features/incidents/repository";
import { SyncEngine } from "./engine";
import { countByStatus, pendingCount } from "./outbox";

const API = process.env.FF_API_URL;
const maybe = API ? describe : describe.skip;

function demoCred(email: string) {
  const file = path.resolve(__dirname, "../../../backend/.demo/credenciales.txt");
  const line = readFileSync(file, "utf-8").split(/\r?\n/).find((l) => l.split("|")[1]?.trim() === email)!;
  return { email, password: line.split("|")[2].trim() };
}

class MemTokens implements TokenStore {
  a: string | null = null;
  r: string | null = null;
  async getAccess() {
    return this.a;
  }
  async getRefresh() {
    return this.r;
  }
  async save(a: string, r: string) {
    this.a = a;
    this.r = r;
  }
  async clear() {
    this.a = this.r = null;
  }
}

maybe("integración con el backend real", () => {
  jest.setTimeout(60_000);
  let tenant: string | null = null;
  const tokens = new MemTokens();
  let dropNextPushResponse = false;
  // El preset de React Native reemplaza `fetch` en Jest: se usa node:http directamente.
  const realFetch = (url: string, init?: RequestInit) =>
    new Promise<Response>((resolve, reject) => {
      const u = new URL(url);
      const req = httpRequest(
        {
          hostname: u.hostname,
          port: u.port,
          path: u.pathname + u.search,
          method: init?.method ?? "GET",
          // Content-Length explícito: el servidor de desarrollo de Django no acepta cuerpos "chunked".
          headers: { ...(init?.headers as Record<string, string>), ...(init?.body ? { "Content-Length": String(Buffer.byteLength(init.body as string)) } : {}) },
        },
        (res) => {
          const chunks: Buffer[] = [];
          res.on("data", (c) => chunks.push(c));
          res.on("end", () => {
            const body = Buffer.concat(chunks).toString("utf-8");
            const status = res.statusCode ?? 0;
            resolve({ status, ok: status >= 200 && status < 300, headers: { get: (h: string) => (res.headers[h.toLowerCase()] as string) ?? null }, text: async () => body } as unknown as Response);
          });
        },
      );
      req.on("error", reject);
      if (init?.body) req.write(init.body as string);
      req.end();
    });
  const fetchFn = async (url: string, init?: RequestInit) => {
    const res = await realFetch(url, init);
    if (dropNextPushResponse && url.endsWith("/sync/push")) {
      dropNextPushResponse = false;
      throw new TypeError("Se cortó la red después de que el servidor aplicó el lote");
    }
    return res;
  };
  const http = new HttpClient(API!, tokens, () => tenant, fetchFn);

  beforeAll(async () => {
    const c = demoCred("conductor@transportes-ejemplo.test");
    const login = await http.request<{ access: string; refresh: string }>("POST", "/auth/login", { email: c.email, password: c.password }, { auth: false });
    await tokens.save(login.access, login.refresh);
    const tenants = await http.request<{ tenant_id: string; name: string }[]>("GET", "/me/tenants");
    tenant = tenants.find((t) => t.name === "Transportes Ejemplo S.A.S.")!.tenant_id;
  });

  test("offline → sync, ACK perdido sin duplicados, pull desde otro dispositivo", async () => {
    const deviceId = randomUUID();
    await http.registerDevice({ id: deviceId, platform: "android", app_version: "0.1.0-test", model_name: "Jest" });
    const db = openNodeDb();
    let online = false;
    const engine = new SyncEngine({ db, api: http, deviceId, isOnline: () => online });
    const ids = { newId: () => randomUUID() };
    const marker = `Prueba integración ${Date.now()}`;
    for (let i = 0; i < 3; i++) createIncident(db, { type: "VIA", severity: "MEDIA", description: `${marker} #${i}` }, ids);
    expect((await engine.sync()).phase).toBe("offline");
    online = true;
    dropNextPushResponse = true; // el servidor aplica pero el teléfono no recibe el ACK
    expect((await engine.syncNow()).phase).toBe("offline");
    expect(countByStatus(db).retry).toBe(3);
    const s = await engine.syncNow();
    expect(s.phase).toBe("synced");
    expect(pendingCount(db)).toBe(0);
    expect(listIncidents(db).every((i) => i.server_version === 1)).toBe(true);

    // Otro dispositivo (bootstrap + pull) ve exactamente 3, sin duplicados.
    const db2 = openNodeDb();
    const device2 = randomUUID();
    await http.registerDevice({ id: device2, platform: "ios", app_version: "0.1.0-test", model_name: "Jest 2" });
    const engine2 = new SyncEngine({ db: db2, api: http, deviceId: device2, isOnline: () => true });
    await engine2.sync();
    expect(listIncidents(db2).filter((i) => i.description.startsWith(marker))).toHaveLength(3);
    expect(engine2.entitlements()?.plan).toBe("PROFESIONAL");
  });
});
