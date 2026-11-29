import { createHmac } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const CRED_FILE = path.resolve(__dirname, "../../backend/.demo/credenciales.txt");
export const EVIDENCE = path.resolve(__dirname, "../../docs/sprint-01/evidencias");

type Cred = { email: string; password: string; otpauth?: string };

/** Lee credenciales FICTICIAS generadas por `datos_demo` (archivo ignorado por Git). */
export function cred(email: string): Cred {
  for (const line of readFileSync(CRED_FILE, "utf-8").split(/\r?\n/)) {
    const parts = line.split("|").map((p) => p.trim());
    const kind = parts[0] ?? "";
    if (kind.startsWith("STAFF") && kind.endsWith(email)) {
      return { email, password: parts[1], otpauth: parts[2] };
    }
    if (kind.startsWith("EMPRESA") && parts[1] === email) {
      return { email, password: parts[2], otpauth: parts.find((p) => p.startsWith("otpauth://")) };
    }
  }
  throw new Error(`Sin credenciales de demo para ${email}. Ejecuta datos_demo.`);
}

function base32(secret: string): Buffer {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const c of secret.replace(/=+$/, "").toUpperCase()) bits += alphabet.indexOf(c).toString(2).padStart(5, "0");
  const bytes = [];
  for (let i = 0; i + 8 <= bits.length; i += 8) bytes.push(parseInt(bits.slice(i, i + 8), 2));
  return Buffer.from(bytes);
}

/** Código TOTP actual (RFC 6238) para la URI otpauth de la cuenta de demo. */
export function totp(otpauth: string, offset = 0): string {
  const secret = new URL(otpauth).searchParams.get("secret")!;
  const counter = Math.floor(Date.now() / 1000 / 30) + offset;
  const buf = Buffer.alloc(8);
  buf.writeBigUInt64BE(BigInt(counter));
  const h = createHmac("sha1", base32(secret)).update(buf).digest();
  const o = h[h.length - 1] & 0x0f;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

// Persistido en disco: un worker nuevo de Playwright no debe reutilizar un código ya aceptado.
const USED_FILE = path.join(tmpdir(), "fleetflow-e2e-totp.json");
const lastUsed = {
  get(k: string): number | undefined {
    return existsSync(USED_FILE) ? JSON.parse(readFileSync(USED_FILE, "utf-8"))[k] : undefined;
  },
  set(k: string, v: number) {
    const data = existsSync(USED_FILE) ? JSON.parse(readFileSync(USED_FILE, "utf-8")) : {};
    data[k] = v;
    writeFileSync(USED_FILE, JSON.stringify(data));
  },
};

/** Código TOTP no usado antes: django-otp rechaza reutilizar el mismo código (protección anti-reuso). */
export async function freshTotp(otpauth: string): Promise<string> {
  for (;;) {
    const step = Math.floor(Date.now() / 1000 / 30);
    if ((lastUsed.get(otpauth) ?? -1) < step) {
      lastUsed.set(otpauth, step);
      return totp(otpauth);
    }
    await new Promise((r) => setTimeout(r, 1000));
  }
}
