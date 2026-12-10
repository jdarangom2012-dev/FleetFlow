/**
 * Cliente HTTP de la API v1. Inyecta el token y la empresa activa (X-Tenant-ID),
 * refresca el token UNA vez ante un 401 (con una sola renovación en curso) y normaliza errores.
 */
import { ApiError, type AiJob, type DraftUpload, type GpsPoint, type GpsResult, type PhotoUpload, type BootstrapResponse, type PullResponse, type PushEvent, type PushResult, type ReceiptUpload, type SyncApi } from "./types";

export interface TokenStore {
  getAccess(): Promise<string | null>;
  getRefresh(): Promise<string | null>;
  save(access: string, refresh: string): Promise<void>;
  clear(): Promise<void>;
}

type FetchFn = (input: string, init?: RequestInit) => Promise<Response>;

/**
 * Convierte un archivo local en una parte de FormData. Por defecto, el formato `{uri, name, type}` de React Native.
 * La app inyecta el `File` de expo-file-system: el `fetch` de Expo (SDK 52+) no acepta `{uri}` y sí un Blob.
 */
export type UploadableFactory = (uri: string, name: string, type: string) => Blob;
const rnUploadable: UploadableFactory = (uri, name, type) => ({ uri, name, type }) as unknown as Blob;

export class HttpClient implements SyncApi {
  private refreshing: Promise<boolean> | null = null;

  constructor(
    private baseUrl: string,
    private tokens: TokenStore,
    private tenantId: () => string | null,
    private fetchFn: FetchFn = (i, init) => fetch(i, init),
    private timeoutMs = 20_000,
    private uploadable: UploadableFactory = rnUploadable,
  ) {}

  async request<T>(method: string, path: string, body?: unknown, opts: { auth?: boolean; retry?: boolean } = {}): Promise<T> {
    const { auth = true, retry = true } = opts;
    const headers: Record<string, string> = { Accept: "application/json" };
    const isForm = typeof FormData !== "undefined" && body instanceof FormData;
    if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
    if (auth) {
      const access = await this.tokens.getAccess();
      if (access) headers.Authorization = `Bearer ${access}`;
      const tenant = this.tenantId();
      if (tenant) headers["X-Tenant-ID"] = tenant;
    }
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), this.timeoutMs);
    let res: Response;
    try {
      res = await this.fetchFn(this.baseUrl + path, { method, headers, body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body), signal: ctrl.signal });
    } catch {
      throw new ApiError(0, "network", "Sin conexión con el servidor");
    } finally {
      clearTimeout(timer);
    }
    if (res.status === 401 && auth && retry && (await this.refreshOnce())) {
      return this.request<T>(method, path, body, { auth, retry: false });
    }
    const text = await res.text();
    const data = text ? JSON.parse(text) : {};
    if (!res.ok) {
      const retryAfter = Number(res.headers.get("Retry-After") ?? "") || undefined;
      throw new ApiError(res.status, data.code ?? "error", data.title ?? "Error", retryAfter, data);
    }
    return data as T;
  }

  /** Una sola renovación simultánea; si falla, la sesión debe iniciarse de nuevo. */
  private refreshOnce(): Promise<boolean> {
    if (!this.refreshing) {
      this.refreshing = (async () => {
        const refresh = await this.tokens.getRefresh();
        if (!refresh) return false;
        try {
          const r = await this.request<{ access: string; refresh: string }>("POST", "/auth/refresh", { refresh }, { auth: false, retry: false });
          await this.tokens.save(r.access, r.refresh);
          return true;
        } catch {
          return false;
        }
      })().finally(() => {
        this.refreshing = null;
      });
    }
    return this.refreshing;
  }

  // ---- Sincronización (SyncApi)
  async push(deviceId: string, pendingCount: number, events: PushEvent[]): Promise<PushResult[]> {
    const r = await this.request<{ results: PushResult[] }>("POST", "/sync/push", { device_id: deviceId, pending_count: pendingCount, events });
    return r.results;
  }

  async results(eventIds: string[]): Promise<PushResult[]> {
    return (await this.request<{ results: PushResult[] }>("POST", "/sync/results", { event_ids: eventIds })).results;
  }

  pull(cursor: string | null, limit = 500): Promise<PullResponse> {
    const q = new URLSearchParams({ limit: String(limit) });
    if (cursor) q.set("cursor", cursor);
    return this.request<PullResponse>("GET", `/sync/pull?${q.toString()}`);
  }

  bootstrap(page: string | null): Promise<BootstrapResponse> {
    return this.request<BootstrapResponse>("GET", `/sync/bootstrap${page ? `?page=${encodeURIComponent(page)}` : ""}`);
  }

  /** Comprobante vía backend (verifica tipo, tamaño y SHA-256). Idempotente por id y por hash. */
  async uploadReceipt(r: ReceiptUpload): Promise<void> {
    const form = new FormData();
    form.append("attachment_id", r.id);
    form.append("expense_id", r.expense_id);
    form.append("sha256", r.sha256);
    const ext = r.mime === "application/pdf" ? "pdf" : r.mime === "image/png" ? "png" : "jpg";
    form.append("file", this.uploadable(r.local_uri, `comprobante.${ext}`, r.mime));
    await this.request("POST", "/attachments", form);
  }

  async uploadPhoto(p: PhotoUpload): Promise<void> {
    const form = new FormData();
    form.append("photo_id", p.id);
    form.append("incident_id", p.incident_id);
    form.append("sha256", p.sha256);
    form.append("file", this.uploadable(p.local_uri, p.mime === "image/png" ? "foto.png" : "foto.jpg", p.mime));
    await this.request("POST", "/incidents/photos", form);
  }

  sendDraft(d: DraftUpload): Promise<AiJob> {
    const form = new FormData();
    form.append("job_id", d.id);
    form.append("kind", d.kind);
    form.append("sha256", d.sha256);
    form.append("captured_at", d.captured_at);
    form.append("consent", "true"); // addDraft exige el consentimiento guardado
    const name = d.mime === "image/png" ? "factura.png" : d.kind === "OCR" ? "factura.jpg" : "voz.m4a";
    form.append("file", this.uploadable(d.local_uri, name, d.mime));
    return this.request<AiJob>("POST", "/ai/jobs", form);
  }

  getDraft(id: string): Promise<AiJob> {
    return this.request<AiJob>("GET", `/ai/jobs/${id}`);
  }

  discardDraft(id: string): Promise<AiJob> {
    return this.request<AiJob>("POST", `/ai/jobs/${id}/discard`);
  }

  uploadGps(deviceId: string, points: GpsPoint[]): Promise<GpsResult> {
    return this.request<GpsResult>("POST", "/tracking/batch", { device_id: deviceId, points });
  }

  registerDevice(device: { id: string; platform: string; app_version: string; model_name: string }) {
    return this.request("POST", "/devices/register", device);
  }
}
