/** Interfaz mínima de base de datos. La implementan expo-sqlite (app) y node:sqlite (pruebas). */
export type SqlValue = string | number | null;

export interface SqlDb {
  exec(sql: string): void;
  run(sql: string, params?: SqlValue[]): { changes: number };
  all<T>(sql: string, params?: SqlValue[]): T[];
  get<T>(sql: string, params?: SqlValue[]): T | undefined;
  /** Ejecuta `fn` en una transacción: todo o nada (escritura + outbox, cursor + cambios). */
  transaction<T>(fn: () => T): T;
  close(): void;
}
