import type { SqlDb } from "./types";

/**
 * Esquema local. Una base por (usuario, empresa): cambiar de empresa nunca mezcla datos.
 * Los tokens NO se guardan aquí (van en SecureStore).
 */
export const MIGRATIONS: string[] = [
  `CREATE TABLE incidents (
     id TEXT PRIMARY KEY,
     type TEXT NOT NULL,
     severity TEXT NOT NULL,
     description TEXT NOT NULL,
     occurred_at TEXT NOT NULL,
     latitude TEXT,
     longitude TEXT,
     status TEXT NOT NULL DEFAULT 'ABIERTA',
     reported_by TEXT,
     server_version INTEGER,           -- última versión confirmada por el servidor
     local_state TEXT NOT NULL,        -- synced | pending | conflict
     deleted INTEGER NOT NULL DEFAULT 0,
     updated_at TEXT NOT NULL
   );`,
  `CREATE TABLE outbox (
     event_id TEXT PRIMARY KEY,
     seq INTEGER NOT NULL,             -- orden de creación (dependencias)
     entity TEXT NOT NULL,
     entity_id TEXT NOT NULL,
     operation TEXT NOT NULL,
     base_version INTEGER,
     schema_version INTEGER NOT NULL DEFAULT 1,
     occurred_at TEXT NOT NULL,
     payload TEXT NOT NULL,
     status TEXT NOT NULL,             -- pending | sending | acked | held | retry | conflict | dead_letter
     attempts INTEGER NOT NULL DEFAULT 0,
     next_attempt_at TEXT,
     last_error TEXT,
     result TEXT,
     created_at TEXT NOT NULL
   );`,
  `CREATE INDEX outbox_status_seq ON outbox(status, seq);`,
  `CREATE TABLE sync_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);`,
  // Sprint 03: servicios asignados (solo lectura + avance local) e inspecciones
  `CREATE TABLE services (
     id TEXT PRIMARY KEY,
     data TEXT NOT NULL,               -- registro del servidor (cliente, paradas, vehículo)
     status TEXT NOT NULL,             -- estado visible (incluye avance local pendiente)
     server_status TEXT NOT NULL,
     scheduled_start TEXT NOT NULL,
     local_state TEXT NOT NULL,        -- synced | pending | conflict
     removed INTEGER NOT NULL DEFAULT 0
   );`,
  `CREATE TABLE inspections (
     id TEXT PRIMARY KEY,
     vehicle_id TEXT NOT NULL,
     service_id TEXT,
     performed_at TEXT NOT NULL,
     result TEXT NOT NULL,             -- OK | HALLAZGOS | CRITICA (el servidor recalcula)
     resolved INTEGER NOT NULL DEFAULT 0,
     items TEXT NOT NULL,
     local_state TEXT NOT NULL
   );`,
  // Sprint 04: gastos, comprobantes locales y anticipos
  `CREATE TABLE expenses (
     id TEXT PRIMARY KEY,
     data TEXT NOT NULL,               -- forma del servidor o la local equivalente
     status TEXT NOT NULL,             -- BORRADOR | PENDIENTE | APROBADO | RECHAZADO | ANULADO
     amount_cop INTEGER NOT NULL,
     occurred_at TEXT NOT NULL,
     local_state TEXT NOT NULL,        -- synced | pending | conflict
     server_version INTEGER
   );`,
  `CREATE TABLE receipts (
     id TEXT PRIMARY KEY,
     expense_id TEXT NOT NULL,
     local_uri TEXT NOT NULL,          -- copia persistente en el almacenamiento de la app
     sha256 TEXT NOT NULL,
     mime TEXT NOT NULL,
     status TEXT NOT NULL,             -- pending | uploaded | failed
     attempts INTEGER NOT NULL DEFAULT 0,
     next_attempt_at TEXT,
     last_error TEXT,
     created_at TEXT NOT NULL
   );`,
  `CREATE TABLE advances (
     id TEXT PRIMARY KEY,
     amount_cop INTEGER NOT NULL,
     delivered_at TEXT NOT NULL,
     status TEXT NOT NULL
   );`,
  // Sprint 07: posiciones por enviar (solo durante un servicio en curso)
  `CREATE TABLE gps_points (
     seq INTEGER PRIMARY KEY AUTOINCREMENT,
     id TEXT NOT NULL UNIQUE,
     service_id TEXT NOT NULL,
     lat REAL NOT NULL,
     lon REAL NOT NULL,
     accuracy REAL NOT NULL,
     speed_kmh REAL,
     heading REAL,
     captured_at TEXT NOT NULL
   );`,
  // Sprint 08: documentos, fotos de novedades y servicio vinculado. Borrar el cursor obliga a descargar todo de nuevo
  // (trae los documentos que el servidor ya tenía); los pendientes del outbox no se tocan.
  `CREATE TABLE documents (
     id TEXT PRIMARY KEY,
     label TEXT NOT NULL,
     number TEXT NOT NULL,
     expires_at TEXT NOT NULL
   );
   CREATE TABLE incident_photos (
     id TEXT PRIMARY KEY,
     incident_id TEXT NOT NULL,
     local_uri TEXT NOT NULL,
     sha256 TEXT NOT NULL,
     mime TEXT NOT NULL,
     status TEXT NOT NULL,             -- pending | uploaded | failed
     attempts INTEGER NOT NULL DEFAULT 0,
     next_attempt_at TEXT,
     last_error TEXT,
     created_at TEXT NOT NULL
   );
   ALTER TABLE incidents ADD COLUMN service_id TEXT;
   DELETE FROM sync_state WHERE key = 'cursor';`,
  // Sprint 09: borradores de gasto por voz o factura
  `CREATE TABLE ai_drafts (
     id TEXT PRIMARY KEY,
     kind TEXT NOT NULL,               -- VOZ | OCR
     local_uri TEXT NOT NULL,
     sha256 TEXT NOT NULL,
     mime TEXT NOT NULL,
     captured_at TEXT NOT NULL,
     status TEXT NOT NULL,             -- pending | sent | ready | failed | quota
     text TEXT NOT NULL,
     result TEXT,
     error TEXT,
     attempts INTEGER NOT NULL DEFAULT 0,
     next_attempt_at TEXT
   );`,
];

export function migrate(db: SqlDb): void {
  db.exec("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)");
  const row = db.get<{ version: number }>("SELECT version FROM schema_version");
  const current = row?.version ?? 0;
  if (current >= MIGRATIONS.length) return;
  db.transaction(() => {
    for (let i = current; i < MIGRATIONS.length; i++) db.exec(MIGRATIONS[i]);
    db.run("DELETE FROM schema_version");
    db.run("INSERT INTO schema_version (version) VALUES (?)", [MIGRATIONS.length]);
  });
}

export function getState(db: SqlDb, key: string): string | undefined {
  return db.get<{ value: string }>("SELECT value FROM sync_state WHERE key = ?", [key])?.value;
}

export function setState(db: SqlDb, key: string, value: string): void {
  db.run("INSERT INTO sync_state (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", [key, value]);
}
