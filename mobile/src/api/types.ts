/** Contrato de sincronización (docs/sprint-00/03-contratos-api.md §3). */
export interface PushEvent {
  event_id: string;
  entity: string;
  entity_id: string;
  operation: "create" | "update" | "delete";
  base_version: number | null;
  schema_version: number;
  occurred_at: string;
  payload: Record<string, unknown>;
}

export interface PushResult {
  event_id: string;
  status: "acked" | "held" | "conflict" | "rejected" | "retry";
  code?: string;
  message?: string;
  entity_version?: number;
  record?: Record<string, unknown>;
  server_version?: number;
  server_record?: Record<string, unknown>;
  retry_after_s?: number;
  was_held?: boolean;
  errors?: { field: string | null; message: string }[];
}

export interface Entitlements {
  plan: string;
  plan_name: string;
  modules: string[];
  subscription_status: "PRUEBA" | "ACTIVA" | "PENDIENTE_PAGO" | "VENCIDA" | "SUSPENDIDA" | "CANCELADA";
  licenses: { used: number; max: number };
  quotas?: Record<string, { limit: number; used: number; resets_at: string }>;
  doc_alert_days?: number[];
  emergency?: { name: string; phone: string };
  gps?: { moving_seconds: number; stopped_seconds: number };
  /** Cuándo los recibió ESTE teléfono (su propio reloj). Informativo: el servidor siempre decide. */
  received_at?: string;
}

export interface PullChange {
  seq: number;
  entity: string;
  id: string;
  version: number;
  op: "upsert" | "delete";
  data?: Record<string, unknown>;
}

export interface PullResponse {
  changes: PullChange[];
  cursor: string;
  has_more: boolean;
  entitlements: Entitlements | null;
}

export interface BootstrapResponse {
  records: { entity: string; id: string; version: number; data: Record<string, unknown> }[];
  next: string | null;
  cursor: string | null;
  entitlements: Entitlements | null;
}

/** Error HTTP normalizado (RFC 7807 del backend). `status = 0` = sin red / tiempo agotado. */
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public retryAfterSeconds?: number,
    /** Datos extra del error (por ejemplo, `change_token` cuando la contraseña es temporal). */
    public body: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

export interface ReceiptUpload {
  id: string;
  expense_id: string;
  local_uri: string;
  sha256: string;
  mime: string;
}

export interface GpsPoint {
  id: string;
  service_id: string;
  lat: number;
  lon: number;
  accuracy: number;
  speed_kmh: number | null;
  heading: number | null;
  captured_at: string;
}

export interface GpsResult {
  accepted: number;
  duplicated: number;
  rejected: { id: string; code: string }[];
  retry: string[];
}

export interface PhotoUpload {
  id: string;
  incident_id: string;
  local_uri: string;
  sha256: string;
  mime: string;
}

/** Propuesta de gasto. Lo que falta o es ambiguo llega vacío: la persona decide. */
export interface AiResult {
  amount_cop: number | null;
  amount_options: number[];
  category: string | null;
  category_options: string[];
  vendor_name: string;
  date: string | null;
  fuel: { fuel_type: string | null; quantity: string | null; unit: "GAL" | "L" | null; odometer_km: number | null } | null;
  missing: string[];
  warnings: string[];
}

export interface AiJob {
  id: string;
  kind: string;
  status: string;
  text: string;
  result: AiResult | null;
  error_code: string;
}

export interface DraftUpload {
  id: string;
  kind: string;
  local_uri: string;
  sha256: string;
  mime: string;
  captured_at: string;
}

export interface SyncApi {
  /** Voz o factura: envía el archivo y consulta la propuesta. Opcionales. */
  sendDraft?(d: DraftUpload): Promise<AiJob>;
  getDraft?(id: string): Promise<AiJob>;
  /** Sube una foto de novedad (multipart). Opcional. */
  uploadPhoto?(p: PhotoUpload): Promise<void>;
  /** Envía posiciones de los propios viajes (hasta 500). Opcional. */
  uploadGps?(deviceId: string, points: GpsPoint[]): Promise<GpsResult>;
  /** Sube un comprobante (multipart). Opcional: servidores sin comprobantes no lo implementan. */
  uploadReceipt?(r: ReceiptUpload): Promise<void>;
  push(deviceId: string, pendingCount: number, events: PushEvent[]): Promise<PushResult[]>;
  results(eventIds: string[]): Promise<PushResult[]>;
  pull(cursor: string | null, limit?: number): Promise<PullResponse>;
  bootstrap(page: string | null): Promise<BootstrapResponse>;
}
