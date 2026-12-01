import { AppState } from "react-native";
import { act, fireEvent, render, screen } from "@testing-library/react-native";

import { ApiError, type AiResult, type Entitlements, type SyncApi } from "../../api/types";
import { openNodeDb } from "../../db/nodeDb";
import type { SqlDb } from "../../db/types";
import { SyncEngine } from "../../sync/engine";
import { ThemeProvider } from "../../ui/theme";
import { ExpenseForm, ExpensesScreen } from "../expenses/screens";
import { listExpenses } from "../expenses/repository";
import { upsertServiceFromServer } from "../services/repository";
import { addDraft, getDraft, giveAiConsent, listDrafts, pendingDrafts, syncDrafts } from "./drafts";
import { VoiceScreen, type Recorder } from "./screens";

let n = 0;
const ids = { newId: () => `00000000-0000-4000-d000-${String(++n).padStart(12, "0")}` };
const file = { localUri: "file:///a.m4a", sha256: "a".repeat(64), mime: "audio/mp4" };
const wrap = (el: React.ReactElement) => render(<ThemeProvider>{el}</ThemeProvider>);

const result = (over: Partial<AiResult> = {}): AiResult => ({
  amount_cop: 18000, amount_options: [], category: "PEAJE", category_options: [], vendor_name: "", date: null, fuel: null, missing: [], warnings: [], ...over,
});

function setup(consent = true): SqlDb {
  const db = openNodeDb();
  if (consent) giveAiConsent(db);
  upsertServiceFromServer(db, {
    id: "svc-1", reference: "R", customer: "Cliente Ficticio", scheduled_start: "2026-12-01T14:00:00Z", scheduled_end: "2026-12-01T16:00:00Z",
    passengers_count: 1, notes: "", status: "EN_CAMINO", version: 1, vehicle: { id: "v1", plate: "ABC123", odometer_km: 1 }, odometer_start: 0, stops: [],
  });
  return db;
}

const job = (status: string, r: AiResult | null = null, error_code = "") => ({ id: "x", kind: "VOZ", status, text: r ? "peaje dieciocho mil" : "", result: r, error_code });
const api = (send: SyncApi["sendDraft"], get: SyncApi["getDraft"] = async () => job("PROCESANDO")): SyncApi => ({
  push: async () => [], results: async () => [],
  pull: async () => ({ changes: [], cursor: "1", has_more: false, entitlements: null }),
  bootstrap: async () => ({ records: [], next: null, cursor: "0", entitlements: null }),
  sendDraft: send, getDraft: get,
});

test("sin consentimiento no se guarda nada", () => {
  expect(() => addDraft(setup(false), { kind: "VOZ", ...file }, ids)).toThrow();
});

test("sin conexión queda en cola; al volver se envía y trae la propuesta", async () => {
  const db = setup();
  const id = addDraft(db, { kind: "VOZ", ...file }, ids);
  await syncDrafts(db, api(async () => { throw new ApiError(0, "network", "Sin conexión"); }));
  expect(getDraft(db, id)!.status).toBe("pending");
  await syncDrafts(db, api(async () => job("PENDIENTE")), undefined, undefined, true);
  expect(getDraft(db, id)!.status).toBe("sent");
  await syncDrafts(db, api(async () => job("PENDIENTE"), async () => job("LISTO", result())));
  expect(getDraft(db, id)).toMatchObject({ status: "ready", result: { amount_cop: 18000 } });
  expect(listExpenses(db)).toHaveLength(0); // nunca crea un gasto solo
});

test.each([
  ["FALLIDO", "nothing_found", "failed", /a mano/],
  ["SIN_CUOTA", "quota_exceeded", "quota", /cuota/],
])("%s se explica y permite registrar a mano", async (status, code, local, msg) => {
  const db = setup();
  const id = addDraft(db, { kind: "VOZ", ...file }, ids);
  await syncDrafts(db, api(async () => job(status, null, code)));
  expect(getDraft(db, id)!.status).toBe(local);
  expect(getDraft(db, id)!.error).toMatch(msg);
});

test("archivo rechazado no se reintenta; suspensión sí espera", async () => {
  const db = setup();
  const a = addDraft(db, { kind: "VOZ", ...file }, ids);
  await syncDrafts(db, api(async () => { throw new ApiError(415, "unsupported_file", "Formato no aceptado"); }));
  expect(getDraft(db, a)!.status).toBe("failed");
  const b = addDraft(db, { kind: "VOZ", ...file }, ids);
  await syncDrafts(db, api(async () => { throw new ApiError(403, "subscription_suspended", "Suspendida"); }));
  expect(getDraft(db, b)!.status).toBe("pending");
});

test("un fallo de la IA no frena la sincronización", async () => {
  const db = setup();
  addDraft(db, { kind: "VOZ", ...file }, ids);
  const st = await new SyncEngine({ db, api: api(async () => { throw new ApiError(500, "error", "Falla"); }), deviceId: "d", isOnline: () => true }).sync();
  expect(st.phase).toBe("synced");
  expect(st.pending).toBe(1);
  expect(pendingDrafts(db)).toBe(1);
});

function ready(db: SqlDb, r: AiResult, kind: "VOZ" | "OCR" = "VOZ") {
  const id = addDraft(db, { kind, ...file, mime: kind === "OCR" ? "image/jpeg" : file.mime }, ids);
  db.run("UPDATE ai_drafts SET status = 'ready', result = ?, text = 'peaje dieciocho mil' WHERE id = ?", [JSON.stringify(r), id]);
  return getDraft(db, id)!;
}

test("revisar: llega lleno, se corrige, y el gasto lleva el vínculo", async () => {
  const db = setup();
  const d = ready(db, result());
  await wrap(<ExpenseForm db={db} newId={ids.newId} draft={d} capture={async () => null} onSaved={() => undefined} onCancel={() => undefined} />);
  expect(screen.getByText(/Revisa antes de guardar/)).toBeTruthy();
  expect(screen.getByTestId("expense-amount").props.value).toBe("18.000");
  await fireEvent.changeText(screen.getByTestId("expense-amount"), "19.000");
  await fireEvent.press(screen.getByTestId("expense-save"));
  const ev = JSON.parse(db.get<{ payload: string }>("SELECT payload FROM outbox")!.payload);
  expect(ev).toMatchObject({ amount_cop: 19000, category: "PEAJE", ai_job_id: d.id });
  expect(listDrafts(db)).toHaveLength(0);
});

test("valor en duda: no viene escrito, ofrece opciones y no deja guardar vacío", async () => {
  const db = setup();
  const d = ready(db, result({ amount_cop: null, amount_options: [20000, 30000], missing: ["amount_cop"], warnings: ["Escuché más de un valor. Elige el correcto."] }));
  await wrap(<ExpenseForm db={db} newId={ids.newId} draft={d} capture={async () => null} onSaved={() => undefined} onCancel={() => undefined} />);
  expect(screen.getByTestId("expense-amount").props.value).toBe("");
  await fireEvent.press(screen.getByTestId("expense-save"));
  expect(listExpenses(db)).toHaveLength(0);
  await fireEvent.press(screen.getByText("$30.000"));
  expect(screen.getByTestId("expense-amount").props.value).toBe("30.000");
});

test("factura: la foto queda como comprobante y la fecha de la factura se elige", async () => {
  const db = setup();
  const d = ready(db, result({ date: "2026-11-28" }), "OCR");
  await wrap(<ExpenseForm db={db} newId={ids.newId} draft={d} capture={async () => null} onSaved={() => undefined} onCancel={() => undefined} />);
  await fireEvent.press(screen.getByText("28/11/2026 (factura)"));
  await fireEvent.press(screen.getByTestId("expense-save"));
  expect(listExpenses(db)[0].data.occurred_at).toBe("2026-11-28T17:00:00.000Z"); // mediodía en Colombia
  expect(listExpenses(db)[0].receiptsLocal).toBe(1);
});

test("registrar a mano tras un fallo no vincula el trabajo", async () => {
  const db = setup();
  const id = addDraft(db, { kind: "VOZ", ...file }, ids);
  db.run("UPDATE ai_drafts SET status = 'failed' WHERE id = ?", [id]);
  await wrap(<ExpenseForm db={db} newId={ids.newId} draft={getDraft(db, id)} capture={async () => null} onSaved={() => undefined} onCancel={() => undefined} />);
  await fireEvent.press(screen.getByText("Peajes"));
  await fireEvent.changeText(screen.getByTestId("expense-amount"), "9000");
  await fireEvent.press(screen.getByTestId("expense-save"));
  expect(JSON.parse(db.get<{ payload: string }>("SELECT payload FROM outbox")!.payload).ai_job_id).toBeUndefined();
});

const recorder = (): jest.Mocked<Recorder> => ({ start: jest.fn(async () => undefined), stop: jest.fn(async (_id: string) => file as { localUri: string; sha256: string; mime: string } | null), cancel: jest.fn(async () => undefined) });

test("grabar: pide consentimiento, avisa del vehículo detenido y guarda", async () => {
  const db = setup(false);
  const r = recorder();
  const saved = jest.fn();
  await wrap(<VoiceScreen db={db} newId={ids.newId} recorder={r} onSaved={saved} onCancel={() => undefined} />);
  expect(screen.queryByText("Grabar")).toBeNull();
  expect(screen.getByText(/vehículo detenido/)).toBeTruthy();
  await fireEvent.press(screen.getByText("Aceptar"));
  await fireEvent.press(screen.getByText("Grabar"));
  await fireEvent.press(screen.getByText("Terminar"));
  expect(saved).toHaveBeenCalled();
  expect(listDrafts(db)).toHaveLength(1);
});

test("a los 60 segundos se detiene sola y salir cierra el micrófono", async () => {
  jest.useFakeTimers();
  try {
    const db = setup();
    const r = recorder();
    const v = await wrap(<VoiceScreen db={db} newId={ids.newId} recorder={r} onSaved={() => undefined} onCancel={() => undefined} />);
    await fireEvent.press(screen.getByText("Grabar"));
    for (let i = 0; i < 61; i++) await act(async () => { jest.advanceTimersByTime(1000); });
    expect(r.stop).toHaveBeenCalledTimes(1);
    await fireEvent.press(screen.getByText("Grabar"));
    await v.unmount();
    expect(r.cancel).toHaveBeenCalledTimes(1);
  } finally {
    jest.useRealTimers();
  }
});

test("si la app pasa a segundo plano, la grabación termina y se guarda", async () => {
  const listeners: ((s: string) => void)[] = [];
  const spy = jest.spyOn(AppState, "addEventListener").mockImplementation(((_e: string, fn: (s: string) => void) => {
    listeners.push(fn);
    return { remove: () => undefined };
  }) as never);
  const db = setup();
  const r = recorder();
  await wrap(<VoiceScreen db={db} newId={ids.newId} recorder={r} onSaved={() => undefined} onCancel={() => undefined} />);
  await fireEvent.press(screen.getByText("Grabar"));
  await act(async () => listeners.forEach((f) => f("background")));
  expect(r.stop).toHaveBeenCalledTimes(1);
  expect(listDrafts(db)).toHaveLength(1);
  spy.mockImplementation((() => ({ remove: () => undefined })) as never); // el simulado de RN no se puede restaurar
});

test("micrófono negado: explica y no guarda", async () => {
  const db = setup();
  const r = recorder();
  r.start.mockRejectedValueOnce(new Error("Sin permiso para usar el micrófono."));
  await wrap(<VoiceScreen db={db} newId={ids.newId} recorder={r} onSaved={() => undefined} onCancel={() => undefined} />);
  await fireEvent.press(screen.getByText("Grabar"));
  expect(screen.getByText(/Sin permiso para usar el micrófono/)).toBeTruthy();
  expect(listDrafts(db)).toHaveLength(0);
});

const ent = (modules: string[]): Entitlements => ({ modules, received_at: new Date().toISOString() }) as unknown as Entitlements;

test("los botones de IA solo aparecen con el plan", async () => {
  const db = setup();
  const v = await wrap(<ExpensesScreen db={db} entitlements={ent(["CORE"])} onNew={() => undefined} />);
  expect(screen.queryByText(/Gasto por voz/)).toBeNull();
  await v.unmount();
  await wrap(<ExpensesScreen db={db} entitlements={ent(["CORE", "VOICE", "OCR"])} onNew={() => undefined} onVoice={() => undefined} onScan={() => undefined} />);
  expect(screen.getByText(/Gasto por voz/)).toBeTruthy();
  expect(screen.getByText(/Leer factura/)).toBeTruthy();
});
