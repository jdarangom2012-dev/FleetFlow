import { HttpClient } from "../../api/http";
import { ApiError, type PushEvent, type PushResult, type ReceiptUpload, type SyncApi } from "../../api/types";
import { openNodeDb } from "../../db/nodeDb";
import { SyncEngine } from "../../sync/engine";
import { countByStatus, pendingCount } from "../../sync/outbox";
import {
  addReceipt,
  createExpense,
  estimatedBalance,
  ExpenseValidationError,
  formatCop,
  formatKm,
  formatQuantity,
  receiptsNeedingAttention,
  getExpense,
  parseCop,
  parseQuantity,
  pendingReceipts,
  receiptsToUpload,
  upsertAdvanceFromServer,
  upsertExpenseFromServer,
} from "./repository";

let n = 0;
const ids = { newId: () => `00000000-0000-4000-a000-${String(++n).padStart(12, "0")}` };

const fuelInput = {
  vehicleId: "veh-1",
  category: "COMBUSTIBLE",
  amountText: "120.000",
  vendorName: "Estación Ficticia",
  fuel: { fuelType: "ACPM", quantityText: "8,5", unit: "GAL" as const, odometerText: "45210", fullTank: true },
};

const serverRecord = (e: PushEvent, over: Record<string, unknown> = {}) => ({
  id: e.entity_id,
  vehicle_id: "veh-1",
  category: e.payload.category,
  amount_cop: e.payload.amount_cop,
  occurred_at: e.occurred_at,
  vendor_name: e.payload.vendor_name,
  notes: "",
  status: "PENDIENTE",
  fuel: e.payload.fuel ?? null,
  version: 1,
  ...over,
});

function fakeApi(opts: { upload?: (r: ReceiptUpload) => Promise<void>; pullChanges?: () => unknown[] } = {}) {
  const uploads: ReceiptUpload[] = [];
  const api: SyncApi = {
    push: async (_d, _p, events: PushEvent[]): Promise<PushResult[]> =>
      events.map((e) => ({ event_id: e.event_id, status: "acked", entity_version: 1, record: serverRecord(e) })),
    results: async () => [],
    pull: async () => ({ changes: (opts.pullChanges?.() ?? []) as never, cursor: "1", has_more: false, entitlements: null }),
    bootstrap: async () => ({ records: [], next: null, cursor: "0", entitlements: null }),
    uploadReceipt: async (r) => {
      uploads.push(r);
      if (opts.upload) await opts.upload(r);
    },
  };
  return { api, uploads };
}

test("dinero en pesos enteros: acepta 120.000 y rechaza decimales, cero y texto", () => {
  expect(parseCop("120.000")).toBe(120000);
  expect(parseCop("$ 85000")).toBe(85000);
  expect(parseCop("120000,50")).toBeNull();
  expect(parseCop("0")).toBeNull();
  expect(parseCop("abc")).toBeNull();
  expect(parseQuantity("8,5")).toBe("8.500");
  expect(parseQuantity("-1")).toBeNull();
  expect(formatCop(280000)).toBe("$280.000");
});

test("combustible exige tipo, cantidad y odómetro; los errores son por campo", () => {
  const db = openNodeDb();
  try {
    createExpense(db, { ...fuelInput, fuel: { ...fuelInput.fuel, fuelType: "", quantityText: "", odometerText: "x" } }, ids);
    throw new Error("debió fallar");
  } catch (e) {
    expect(e).toBeInstanceOf(ExpenseValidationError);
    expect(Object.keys((e as ExpenseValidationError).fields).sort()).toEqual(["fuelType", "odometer", "quantity"]);
  }
  expect(pendingCount(db)).toBe(0); // nada a medias
});

test("sin red: gasto y outbox en una transacción, con comprobante esperando", () => {
  const db = openNodeDb();
  const e = createExpense(db, fuelInput, ids);
  addReceipt(db, { expenseId: e.id, localUri: "file:///comprobantes/a.jpg", sha256: "ab".repeat(32), mime: "image/jpeg" }, ids);
  expect(getExpense(db, e.id)!.local_state).toBe("pending");
  expect(getExpense(db, e.id)!.data.fuel!.quantity).toBe("8.500");
  expect(pendingCount(db)).toBe(1);
  expect(pendingReceipts(db)).toBe(1);
  // El comprobante no se sube antes de que el gasto exista en el servidor.
  expect(receiptsToUpload(db, new Date())).toHaveLength(0);
});

test("al volver la red: primero el gasto, luego el comprobante; queda sincronizado", async () => {
  const db = openNodeDb();
  const e = createExpense(db, fuelInput, ids);
  addReceipt(db, { expenseId: e.id, localUri: "file:///comprobantes/b.jpg", sha256: "cd".repeat(32), mime: "image/jpeg" }, ids);
  const { api, uploads } = fakeApi();
  await new SyncEngine({ db, api, deviceId: "d", isOnline: () => true }).sync();
  expect(countByStatus(db).acked).toBe(1);
  expect(uploads.map((u) => u.expense_id)).toEqual([e.id]);
  expect(pendingReceipts(db)).toBe(0);
  expect(getExpense(db, e.id)!.local_state).toBe("synced");
});

test("comprobante: error de red reintenta con espera; archivo rechazado (4xx) va a revisión", async () => {
  const db = openNodeDb();
  const a = createExpense(db, fuelInput, ids);
  addReceipt(db, { expenseId: a.id, localUri: "file:///c/1.jpg", sha256: "11".repeat(32), mime: "image/jpeg" }, ids);
  const net = fakeApi({ upload: async () => Promise.reject(new ApiError(0, "network", "Sin conexión")) });
  await new SyncEngine({ db, api: net.api, deviceId: "d", isOnline: () => true, random: () => 0.5 }).sync();
  const r1 = db.get<{ status: string; attempts: number; next_attempt_at: string }>("SELECT * FROM receipts");
  expect(r1!.status).toBe("pending");
  expect(r1!.attempts).toBe(1);
  expect(new Date(r1!.next_attempt_at).getTime()).toBeGreaterThan(Date.now());

  db.run("UPDATE receipts SET next_attempt_at = NULL");
  const bad = fakeApi({ upload: async () => Promise.reject(new ApiError(422, "invalid_file", "El archivo no es una imagen válida")) });
  await new SyncEngine({ db, api: bad.api, deviceId: "d", isOnline: () => true }).sync();
  const r2 = db.get<{ status: string; last_error: string }>("SELECT * FROM receipts");
  expect(r2!.status).toBe("failed");
  expect(r2!.last_error).toContain("no es una imagen");
});

test("el pull no pisa un gasto con cambios locales pendientes, y sí trae la aprobación después", () => {
  const db = openNodeDb();
  const e = createExpense(db, fuelInput, ids);
  upsertExpenseFromServer(db, { ...e.data, status: "APROBADO", version: 2 });
  expect(getExpense(db, e.id)!.status).toBe("PENDIENTE"); // sigue en el outbox
  db.run("UPDATE outbox SET status = 'acked'");
  upsertExpenseFromServer(db, { ...e.data, status: "RECHAZADO", status_reason: "Comprobante ilegible", version: 3 });
  const after = getExpense(db, e.id)!;
  expect(after.status).toBe("RECHAZADO");
  expect(after.data.status_reason).toBe("Comprobante ilegible");
});

test("saldo estimado = anticipos vigentes − gastos aprobados", () => {
  const db = openNodeDb();
  upsertAdvanceFromServer(db, { id: "adv-1", amount_cop: 500000, delivered_at: "2026-11-28T12:00:00Z", status: "ENTREGADO" });
  upsertAdvanceFromServer(db, { id: "adv-2", amount_cop: 100000, delivered_at: "2026-11-28T12:00:00Z", status: "ANULADO" });
  upsertExpenseFromServer(db, { id: "e1", vehicle_id: "veh-1", category: "PEAJE", amount_cop: 18000, occurred_at: "2026-11-28T13:00:00Z", vendor_name: "", notes: "", status: "APROBADO", fuel: null, version: 2 });
  upsertExpenseFromServer(db, { id: "e2", vehicle_id: "veh-1", category: "ALIMENTACION", amount_cop: 30000, occurred_at: "2026-11-28T14:00:00Z", vendor_name: "", notes: "", status: "PENDIENTE", fuel: null, version: 1 });
  expect(estimatedBalance(db)).toEqual({ advances: 500000, approved: 18000, pending: 30000, balance: 482000 });
});

test("base del conductor: lo ya liquidado no se resta del saldo", () => {
  const db = openNodeDb();
  upsertAdvanceFromServer(db, { id: "b-1", amount_cop: 60000, delivered_at: "2026-12-14T12:00:00Z", status: "LIQUIDADO" });
  upsertAdvanceFromServer(db, { id: "b-2", amount_cop: 40000, delivered_at: "2026-12-15T12:00:00Z", status: "ENTREGADO" });
  upsertExpenseFromServer(db, { id: "g1", vehicle_id: "veh-1", category: "PEAJE", amount_cop: 50000, occurred_at: "2026-12-14T13:00:00Z", vendor_name: "", notes: "", status: "APROBADO", settled: true, fuel: null, version: 3 });
  upsertExpenseFromServer(db, { id: "g2", vehicle_id: "veh-1", category: "PEAJE", amount_cop: 12500, occurred_at: "2026-12-15T13:00:00Z", vendor_name: "", notes: "", status: "APROBADO", settled: false, fuel: null, version: 2 });
  expect(estimatedBalance(db)).toEqual({ advances: 40000, approved: 12500, pending: 0, balance: 27500 });
});

test("formatos colombianos: 8,5 gal y 45.300 km; reintento forzado ignora la espera", () => {
  expect(formatQuantity("8.500")).toBe("8,5");
  expect(formatQuantity("12.000")).toBe("12");
  expect(formatKm(45300)).toBe("45.300 km");
  const db = openNodeDb();
  const e = createExpense(db, fuelInput, ids);
  addReceipt(db, { expenseId: e.id, localUri: "file:///c/x.jpg", sha256: "ee".repeat(32), mime: "image/jpeg" }, ids);
  db.run("UPDATE outbox SET status = 'acked'");
  db.run("UPDATE receipts SET next_attempt_at = '2999-01-01T00:00:00Z', last_error = 'Sin conexión'");
  expect(receiptsToUpload(db, new Date())).toHaveLength(0);
  expect(receiptsToUpload(db, new Date(), true)).toHaveLength(1);
  expect(receiptsNeedingAttention(db)[0]).toMatchObject({ amount_cop: 120000, category: "COMBUSTIBLE", last_error: "Sin conexión" });
});

test("subida del comprobante: multipart con el archivo de la fábrica inyectada (Blob, no {uri})", async () => {

  const seen: { url: string; init?: RequestInit }[] = [];
  const tokens = { getAccess: async () => "a", getRefresh: async () => "r", save: async () => undefined, clear: async () => undefined };
  const made: string[] = [];
  const http = new HttpClient(
    "http://api.test/api/v1",
    tokens,
    () => "tenant-1",
    async (url, init) => {
      seen.push({ url, init });
      return new Response(JSON.stringify({ id: "x" }), { status: 201 });
    },
    20_000,
    (uri, name, type) => {
      made.push(`${uri}|${name}|${type}`);
      return new Blob(["fake"], { type });
    },
  );
  await http.uploadReceipt({ id: "att-1", expense_id: "exp-1", local_uri: "file:///c/a.jpg", sha256: "ab".repeat(32), mime: "image/jpeg" });
  expect(made).toEqual(["file:///c/a.jpg|comprobante.jpg|image/jpeg"]);
  expect(seen[0].url).toBe("http://api.test/api/v1/attachments");
  const body = seen[0].init!.body as FormData;
  expect(body).toBeInstanceOf(FormData);
  expect(body.get("expense_id")).toBe("exp-1");
  expect(body.get("file")).toBeInstanceOf(Blob);
  expect((seen[0].init!.headers as Record<string, string>)["Content-Type"]).toBeUndefined();
  expect((seen[0].init!.headers as Record<string, string>)["X-Tenant-ID"]).toBe("tenant-1");
});
