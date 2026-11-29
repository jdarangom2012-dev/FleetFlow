/**
 * Servidor falso en memoria con la MISMA semántica que el backend (apps/sync/services.py):
 * idempotencia por event_id, held con suspensión, conflictos por versión, pull con cursor.
 * Permite simular red caída, ACK perdido, 401/403/429 y 5xx.
 */
import { ApiError, type BootstrapResponse, type PullResponse, type PushEvent, type PushResult, type SyncApi } from "../../api/types";

type Rec = { id: string; version: number; deleted: boolean; data: Record<string, unknown> };

export class FakeServer implements SyncApi {
  records = new Map<string, Rec>();
  events = new Map<string, { hash: string; result: PushResult; ev: PushEvent }>();
  log: { seq: number; id: string }[] = [];
  suspended = false;
  online = true;
  /** El servidor aplica el lote pero la respuesta se pierde (ACK perdido). */
  loseNextAck = false;
  failNext: ApiError | null = null;
  pushCalls = 0;

  private seq = 0;

  private guard() {
    if (!this.online) throw new ApiError(0, "network", "Sin red");
    if (this.failNext) {
      const e = this.failNext;
      this.failNext = null;
      throw e;
    }
  }

  private hash(ev: PushEvent) {
    return JSON.stringify([ev.entity, ev.entity_id, ev.operation, ev.base_version, ev.payload]);
  }

  private apply(ev: PushEvent): PushResult {
    const rec = this.records.get(ev.entity_id);
    if (ev.entity === "vehicle") return { event_id: ev.event_id, status: "rejected", code: "not_syncable_offline" };
    if (ev.operation === "create") {
      if (String(ev.payload.description ?? "").length < 3) return { event_id: ev.event_id, status: "rejected", code: "validation_error", message: "Datos inválidos" };
      const r: Rec = rec ?? { id: ev.entity_id, version: 1, deleted: false, data: { ...ev.payload, status: "ABIERTA" } };
      this.records.set(r.id, r);
      this.log.push({ seq: ++this.seq, id: r.id });
      return { event_id: ev.event_id, status: "acked", entity_version: r.version, record: this.shape(r) };
    }
    if (!rec || rec.deleted) return { event_id: ev.event_id, status: "rejected", code: "not_found" };
    if (ev.base_version !== rec.version) {
      return { event_id: ev.event_id, status: "conflict", code: "version_conflict", server_version: rec.version, server_record: this.shape(rec) };
    }
    rec.version += 1;
    if (ev.operation === "delete") rec.deleted = true;
    else rec.data = { ...rec.data, ...ev.payload };
    this.log.push({ seq: ++this.seq, id: rec.id });
    return { event_id: ev.event_id, status: "acked", entity_version: rec.version, record: this.shape(rec) };
  }

  shape(r: Rec) {
    return { id: r.id, version: r.version, status: "ABIERTA", updated_at: "2026-11-29T00:00:00Z", reported_by: "u1", latitude: null, longitude: null, ...r.data };
  }

  /** Cambio hecho por otra persona en el servidor (para probar pull y conflictos). */
  serverEdit(id: string, data: Record<string, unknown>) {
    const r = this.records.get(id)!;
    r.version += 1;
    r.data = { ...r.data, ...data };
    this.log.push({ seq: ++this.seq, id });
  }

  reactivate() {
    this.suspended = false;
    for (const [id, e] of this.events) {
      if (e.result.status === "held") this.events.set(id, { ...e, result: { ...this.apply(e.ev), was_held: true } });
    }
  }

  async push(_deviceId: string, _pending: number, events: PushEvent[]): Promise<PushResult[]> {
    this.guard();
    this.pushCalls++;
    const out = events.map((ev) => {
      const prev = this.events.get(ev.event_id);
      if (prev) return prev.hash === this.hash(ev) ? prev.result : { event_id: ev.event_id, status: "rejected" as const, code: "payload_mismatch" };
      const result: PushResult = this.suspended ? { event_id: ev.event_id, status: "held", code: "subscription_suspended" } : this.apply(ev);
      this.events.set(ev.event_id, { hash: this.hash(ev), result, ev });
      return result;
    });
    if (this.loseNextAck) {
      this.loseNextAck = false;
      throw new ApiError(0, "network", "Se perdió la respuesta");
    }
    return out;
  }

  async results(ids: string[]): Promise<PushResult[]> {
    this.guard();
    return ids.map((id) => this.events.get(id)?.result).filter(Boolean) as PushResult[];
  }

  async pull(cursor: string | null): Promise<PullResponse> {
    this.guard();
    const since = cursor ? Number(cursor) : 0;
    const rows = this.log.filter((l) => l.seq > since);
    const latest = new Map(rows.map((r) => [r.id, r]));
    const changes = [...latest.values()].map((l) => {
      const r = this.records.get(l.id)!;
      return r.deleted
        ? { seq: l.seq, entity: "incident", id: r.id, version: r.version, op: "delete" as const }
        : { seq: l.seq, entity: "incident", id: r.id, version: r.version, op: "upsert" as const, data: this.shape(r) };
    });
    return { changes, cursor: String(rows.length ? rows[rows.length - 1].seq : since), has_more: false, entitlements: this.entitlements() };
  }

  async bootstrap(): Promise<BootstrapResponse> {
    this.guard();
    const records = [...this.records.values()].filter((r) => !r.deleted).map((r) => ({ entity: "incident", id: r.id, version: r.version, data: this.shape(r) }));
    return { records, next: null, cursor: String(this.seq), entitlements: this.entitlements() };
  }

  entitlements() {
    return {
      plan: "PROFESIONAL",
      plan_name: "Profesional",
      modules: ["CORE", "GPS"],
      subscription_status: this.suspended ? ("SUSPENDIDA" as const) : ("ACTIVA" as const),
      licenses: { used: 0, max: 25 },
    };
  }
}
