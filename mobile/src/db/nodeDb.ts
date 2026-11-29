/**
 * Adaptador de pruebas sobre el SQLite integrado de Node (node:sqlite).
 * Misma interfaz que la app: las pruebas ejercitan el SQL real del outbox y del motor.
 */
import { migrate } from "./schema";
import type { SqlDb, SqlValue } from "./types";

// eslint-disable-next-line @typescript-eslint/no-require-imports
const { DatabaseSync } = require("node:sqlite") as typeof import("node:sqlite");

export function openNodeDb(path = ":memory:"): SqlDb {
  const native = new DatabaseSync(path);
  let depth = 0;
  const db: SqlDb = {
    exec: (sql) => native.exec(sql),
    run: (sql, params: SqlValue[] = []) => ({ changes: Number(native.prepare(sql).run(...params).changes) }),
    all: <T,>(sql: string, params: SqlValue[] = []) => native.prepare(sql).all(...params) as T[],
    get: <T,>(sql: string, params: SqlValue[] = []) => native.prepare(sql).get(...params) as T | undefined,
    transaction: <T,>(fn: () => T) => {
      const sp = `sp${depth++}`;
      native.exec(depth === 1 ? "BEGIN" : `SAVEPOINT ${sp}`);
      try {
        const out = fn();
        native.exec(depth === 1 ? "COMMIT" : `RELEASE ${sp}`);
        return out;
      } catch (e) {
        native.exec(depth === 1 ? "ROLLBACK" : `ROLLBACK TO ${sp}`);
        throw e;
      } finally {
        depth--;
      }
    },
    close: () => native.close(),
  };
  migrate(db);
  return db;
}
