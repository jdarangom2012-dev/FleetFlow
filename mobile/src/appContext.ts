/**
 * Sesión y cliente HTTP únicos del proceso. La interfaz y la tarea de ubicación comparten el mismo cliente:
 * dos clientes renovando el token a la vez parecerían un robo de sesión y el servidor la cerraría.
 */
import Constants from "expo-constants";
import * as Crypto from "expo-crypto";
import { File as FsFile } from "expo-file-system";
import * as SecureStore from "expo-secure-store";

import { HttpClient } from "./api/http";
import { Session } from "./auth/session";

const API_BASE: string = (Constants.expoConfig?.extra as { apiBaseUrl?: string } | undefined)?.apiBaseUrl ?? "http://10.0.2.2:8010/api/v1";

export const newId = () => Crypto.randomUUID();
export const session = new Session(SecureStore);
let activeTenant: string | null = null;
export const setActiveTenant = (id: string | null) => {
  activeTenant = id;
};
export const http = new HttpClient(API_BASE, session, () => activeTenant, undefined, undefined, (uri) => new FsFile(uri) as unknown as Blob);
