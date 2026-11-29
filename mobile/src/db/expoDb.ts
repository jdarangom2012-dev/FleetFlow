import * as Crypto from "expo-crypto";
import * as SecureStore from "expo-secure-store";
import * as SQLite from "expo-sqlite";

import { migrate } from "./schema";
import type { SqlDb, SqlValue } from "./types";

/** Nombre de archivo por (usuario, empresa): no revela correos ni nombres. */
export async function databaseName(userId: string, tenantId: string): Promise<string> {
  const digest = await Crypto.digestStringAsync(Crypto.CryptoDigestAlgorithm.SHA256, `${userId}:${tenantId}`);
  return `ff_${digest.slice(0, 24)}.db`;
}

/** Clave SQLCipher aleatoria por base, guardada en SecureStore (Keychain / Keystore). */
async function encryptionKey(name: string): Promise<string> {
  const keyName = `dbkey_${name.replace(/[^a-zA-Z0-9_]/g, "")}`;
  const existing = await SecureStore.getItemAsync(keyName);
  if (existing) return existing;
  const bytes = Crypto.getRandomBytes(32);
  const key = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  await SecureStore.setItemAsync(keyName, key, { keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY });
  return key;
}

export async function openEncryptedDb(userId: string, tenantId: string): Promise<SqlDb> {
  const name = await databaseName(userId, tenantId);
  const key = await encryptionKey(name);
  const native = SQLite.openDatabaseSync(name);
  native.execSync(`PRAGMA key = "x'${key}'"`); // SQLCipher: clave en hexadecimal
  native.execSync("PRAGMA journal_mode = WAL; PRAGMA foreign_keys = ON;");
  const db: SqlDb = {
    exec: (sql) => native.execSync(sql),
    run: (sql, params: SqlValue[] = []) => ({ changes: native.runSync(sql, params).changes }),
    all: <T,>(sql: string, params: SqlValue[] = []) => native.getAllSync<T>(sql, params),
    get: <T,>(sql: string, params: SqlValue[] = []) => native.getFirstSync<T>(sql, params) ?? undefined,
    transaction: <T,>(fn: () => T) => {
      let out!: T;
      native.withTransactionSync(() => {
        out = fn();
      });
      return out;
    },
    close: () => native.closeSync(),
  };
  migrate(db);
  return db;
}
