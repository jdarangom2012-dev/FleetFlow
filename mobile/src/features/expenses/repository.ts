/**
 * Gastos en el teléfono (Sprint 04). Se registran sin conexión: escritura local + outbox en una transacción.
 * El comprobante se copia a almacenamiento persistente de la app y se sube cuando hay red.
 * Dinero: entero COP, nunca float. Un gasto aprobado no se edita.
 */
import type { SqlDb } from "../../db/types";
import { enqueue, systemClock, type Clock } from "../../sync/outbox";

export const CATEGORIES = [
  { code: "COMBUSTIBLE", label: "Combustible", fuel: true },
  { code: "PEAJE", label: "Peajes" },
  { code: "ALIMENTACION", label: "Alimentación" },
  { code: "PARQUEADERO", label: "Parqueadero" },
  { code: "HOSPEDAJE", label: "Hospedaje" },
  { code: "LAVADO", label: "Lavado" },
  { code: "LUBRICANTES", label: "Lubricantes" },
  { code: "REPUESTOS", label: "Repuestos" },
  { code: "OTROS", label: "Otros" },
] as const;

export const FUEL_TYPES = [
  { value: "ACPM", label: "ACPM (diésel)" },
  { value: "GASOLINA", label: "Gasolina corriente" },
  { value: "EXTRA", label: "Gasolina extra" },
  { value: "GNV", label: "Gas natural" },
] as const;

export type ExpenseStatus = "PENDIENTE" | "APROBADO" | "RECHAZADO" | "ANULADO";

export interface ExpenseData {
  id: string;
  vehicle_id: string;
  vehicle_plate?: string;
  category: string;
  amount_cop: number;
  occurred_at: string;
  vendor_name: string;
  notes: string;
  status: ExpenseStatus;
  status_reason?: string;
  possible_duplicate?: boolean;
  receipts?: number;
  settled?: boolean; // ya entró en una liquidación cerrada
  fuel: { fuel_type: string; quantity: string; unit: "GAL" | "L"; odometer_km: number; full_tank: boolean } | null;
  version?: number;
}

export interface LocalExpense {
  id: string;
  data: ExpenseData;
  status: ExpenseStatus;
  local_state: "synced" | "pending" | "conflict";
  receiptsLocal: number;
}

export class ExpenseValidationError extends Error {
  constructor(public fields: Record<string, string>) {
    super("Datos inválidos");
  }
}

export interface ExpenseInput {
  vehicleId: string;
  serviceId?: string | null;
  category: string;
  amountText: string; // lo que escribe la persona: "120.000" o "120000"
  vendorName?: string;
  notes?: string;
  aiJobId?: string | null;
  occurredAt?: string;
  fuel?: { fuelType: string; quantityText: string; unit: "GAL" | "L"; odometerText: string; fullTank: boolean } | null;
}

/** "120.000" → 120000. Solo enteros positivos; rechaza decimales en pesos. */
export function parseCop(text: string): number | null {
  const clean = text.replace(/[\s$.]/g, "");
  if (!/^\d+$/.test(clean)) return null;
  const n = Number(clean);
  return n > 0 && n <= 50_000_000 ? n : null;
}

/** Cantidad con coma o punto decimal (hasta 3 decimales): "8,5" → "8.500". */
export function parseQuantity(text: string): string | null {
  const t = text.trim().replace(",", ".");
  if (!/^\d+(\.\d{1,3})?$/.test(t) || Number(t) <= 0) return null;
  return Number(t).toFixed(3);
}

export function validateExpense(input: ExpenseInput) {
  const fields: Record<string, string> = {};
  const cat = CATEGORIES.find((c) => c.code === input.category);
  if (!cat) fields.category = "Elige la categoría.";
  const amount = parseCop(input.amountText);
  if (amount == null) fields.amount = "Escribe el valor en pesos, sin decimales. Ejemplo: 120.000";
  let fuel: ExpenseData["fuel"] = null;
  if (cat && "fuel" in cat && cat.fuel) {
    const q = input.fuel ? parseQuantity(input.fuel.quantityText) : null;
    const odo = input.fuel && /^\d+$/.test(input.fuel.odometerText.trim()) ? Number(input.fuel.odometerText.trim()) : null;
    if (!input.fuel?.fuelType) fields.fuelType = "Elige el tipo de combustible.";
    if (q == null) fields.quantity = "Cantidad del recibo. Ejemplo: 8,5";
    if (odo == null) fields.odometer = "Lectura del tablero en km.";
    if (input.fuel && q != null && odo != null) fuel = { fuel_type: input.fuel.fuelType, quantity: q, unit: input.fuel.unit, odometer_km: odo, full_tank: input.fuel.fullTank };
  }
  if (Object.keys(fields).length) throw new ExpenseValidationError(fields);
  return { amount: amount!, fuel };
}

export function createExpense(db: SqlDb, input: ExpenseInput, ids: { newId(): string }, clock: Clock = systemClock): LocalExpense {
  const { amount, fuel } = validateExpense(input);
  const id = ids.newId();
  const now = clock.now().toISOString();
  const data: ExpenseData = {
    id,
    vehicle_id: input.vehicleId,
    category: input.category,
    amount_cop: amount,
    occurred_at: input.occurredAt ?? now,
    vendor_name: (input.vendorName ?? "").trim(),
    notes: (input.notes ?? "").trim(),
    status: "PENDIENTE",
    fuel,
  };
  const payload: Record<string, unknown> = {
    vehicle_id: data.vehicle_id,
    service_id: input.serviceId ?? null,
    category: data.category,
    amount_cop: amount,
    occurred_at: data.occurred_at,
    vendor_name: data.vendor_name,
    notes: data.notes,
  };
  if (fuel) payload.fuel = fuel;
  if (input.aiJobId) payload.ai_job_id = input.aiJobId;
  db.transaction(() => {
    db.run("INSERT INTO expenses (id, data, status, amount_cop, occurred_at, local_state, server_version) VALUES (?, ?, 'PENDIENTE', ?, ?, 'pending', NULL)", [
      id,
      JSON.stringify(data),
      amount,
      data.occurred_at,
    ]);
    enqueue(db, { eventId: ids.newId(), entity: "expense", entityId: id, operation: "create", baseVersion: null, payload, occurredAt: now }, clock);
  });
  return getExpense(db, id)!;
}

type Row = { id: string; data: string; status: ExpenseStatus; local_state: LocalExpense["local_state"] };

function toLocal(db: SqlDb, r: Row): LocalExpense {
  const n = db.get<{ n: number }>("SELECT COUNT(*) AS n FROM receipts WHERE expense_id = ?", [r.id])?.n ?? 0;
  return { id: r.id, data: JSON.parse(r.data), status: r.status, local_state: r.local_state, receiptsLocal: n };
}

export function getExpense(db: SqlDb, id: string): LocalExpense | undefined {
  const r = db.get<Row>("SELECT * FROM expenses WHERE id = ?", [id]);
  return r ? toLocal(db, r) : undefined;
}

export function listExpenses(db: SqlDb): LocalExpense[] {
  return db.all<Row>("SELECT * FROM expenses ORDER BY occurred_at DESC").map((r) => toLocal(db, r));
}

export function upsertExpenseFromServer(db: SqlDb, data: Record<string, unknown>): void {
  const d = data as unknown as ExpenseData;
  const pending =
    (db.get<{ n: number }>("SELECT COUNT(*) AS n FROM outbox WHERE entity = 'expense' AND entity_id = ? AND status IN ('pending','sending','retry','held')", [d.id])?.n ?? 0) > 0;
  if (pending) {
    db.run("UPDATE expenses SET server_version = ? WHERE id = ?", [d.version ?? null, d.id]);
    return;
  }
  db.run(
    `INSERT INTO expenses (id, data, status, amount_cop, occurred_at, local_state, server_version) VALUES (?, ?, ?, ?, ?, 'synced', ?)
     ON CONFLICT(id) DO UPDATE SET data = excluded.data, status = excluded.status, amount_cop = excluded.amount_cop,
       occurred_at = excluded.occurred_at, local_state = 'synced', server_version = excluded.server_version`,
    [d.id, JSON.stringify(d), d.status, d.amount_cop, d.occurred_at, d.version ?? null],
  );
}

export function markExpenseConflict(db: SqlDb, id: string): void {
  db.run("UPDATE expenses SET local_state = 'conflict' WHERE id = ?", [id]);
}

// ----------------------------------------------------------- comprobantes

export function addReceipt(db: SqlDb, r: { expenseId: string; localUri: string; sha256: string; mime: string }, ids: { newId(): string }, clock: Clock = systemClock) {
  db.run("INSERT INTO receipts (id, expense_id, local_uri, sha256, mime, status, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)", [
    ids.newId(),
    r.expenseId,
    r.localUri,
    r.sha256,
    r.mime,
    clock.now().toISOString(),
  ]);
}

export interface Receipt {
  id: string;
  expense_id: string;
  local_uri: string;
  sha256: string;
  mime: string;
  status: string;
  attempts: number;
  next_attempt_at: string | null;
}

/** Comprobantes listos para subir: su gasto ya existe en el servidor (el outbox del gasto fue confirmado).
 *  `force` ("Sincronizar ahora") ignora la espera del backoff. */
export function receiptsToUpload(db: SqlDb, now: Date, force = false): Receipt[] {
  return db.all<Receipt>(
    `SELECT r.* FROM receipts r WHERE r.status = 'pending'
       AND (? = 1 OR r.next_attempt_at IS NULL OR r.next_attempt_at <= ?)
       AND NOT EXISTS (SELECT 1 FROM outbox o WHERE o.entity = 'expense' AND o.entity_id = r.expense_id AND o.operation = 'create' AND o.status <> 'acked')`,
    [force ? 1 : 0, now.toISOString()],
  );
}

/** Para el centro de sincronización: comprobantes que aún no llegan al servidor y por qué. */
export function receiptsNeedingAttention(db: SqlDb): (Receipt & { last_error: string | null; amount_cop: number; category: string })[] {
  return db.all(
    `SELECT r.*, e.amount_cop, json_extract(e.data, '$.category') AS category FROM receipts r
       JOIN expenses e ON e.id = r.expense_id WHERE r.status IN ('pending','failed') ORDER BY r.created_at`,
  );
}

/** Cantidad del recibo en formato colombiano: "8.500" → "8,5". */
export const formatQuantity = (q: string) => String(Number(q)).replace(".", ",");
export const formatKm = (n: number) => `${String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ".")} km`;

export function pendingReceipts(db: SqlDb): number {
  return db.get<{ n: number }>("SELECT COUNT(*) AS n FROM receipts WHERE status = 'pending'")?.n ?? 0;
}

// ------------------------------------------------ base del conductor (anticipos)

export function upsertAdvanceFromServer(db: SqlDb, data: Record<string, unknown>): void {
  db.run(
    `INSERT INTO advances (id, amount_cop, delivered_at, status) VALUES (?, ?, ?, ?)
     ON CONFLICT(id) DO UPDATE SET amount_cop = excluded.amount_cop, delivered_at = excluded.delivered_at, status = excluded.status`,
    [String(data.id), Number(data.amount_cop), String(data.delivered_at), String(data.status)],
  );
}

/** Saldo ESTIMADO para el conductor. La liquidación oficial la hace el área financiera. */
export function estimatedBalance(db: SqlDb) {
  const advances = db.get<{ t: number | null }>("SELECT SUM(amount_cop) AS t FROM advances WHERE status IN ('ENTREGADO','EN_LIQUIDACION')")?.t ?? 0;
  // Los gastos que ya entraron en una liquidación cerrada no se restan: su base también quedó liquidada.
  const approved =
    db.get<{ t: number | null }>("SELECT SUM(amount_cop) AS t FROM expenses WHERE status = 'APROBADO' AND COALESCE(json_extract(data, '$.settled'), 0) = 0")?.t ?? 0;
  const pending = db.get<{ t: number | null }>("SELECT SUM(amount_cop) AS t FROM expenses WHERE status = 'PENDIENTE'")?.t ?? 0;
  return { advances, approved, pending, balance: advances - approved };
}

export const formatCop = (n: number) => `$${Math.round(n).toLocaleString("es-CO").replace(/,/g, ".")}`;
