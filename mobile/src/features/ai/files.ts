import { File } from "expo-file-system";

import type { Draft } from "./drafts";

/** Borra la grabación del teléfono. La foto de una factura confirmada se conserva: es el comprobante del gasto. */
export function deleteDraftFile(d: Draft, confirmed = false): void {
  if (confirmed && d.kind === "OCR") return;
  try {
    const f = new File(d.local_uri);
    if (f.exists) f.delete();
  } catch (e) {
    console.warn("Archivo no borrado", e instanceof Error ? e.message : String(e));
  }
}
