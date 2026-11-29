/**
 * Captura del comprobante: cámara o galería → copia persistente en el almacenamiento privado de la app
 * (sobrevive a reinicios y no depende de la galería) → SHA-256 del archivo. Funciona sin conexión.
 */
import { Directory, File, Paths } from "expo-file-system";
import * as ImagePicker from "expo-image-picker";

export interface CapturedReceipt {
  localUri: string;
  sha256: string;
  mime: string;
}

export class ReceiptPermissionError extends Error {}

async function persist(sourceUri: string, mime: string, id: string): Promise<CapturedReceipt> {
  const dir = new Directory(Paths.document, "comprobantes");
  if (!dir.exists) dir.create({ intermediates: true });
  const ext = mime === "image/png" ? "png" : "jpg";
  const dest = new File(dir, `${id}.${ext}`);
  await new File(sourceUri).copy(dest);
  const sha256 = (await dest.digest("SHA-256")).toLowerCase();
  return { localUri: dest.uri, sha256, mime };
}

export async function captureReceipt(source: "camera" | "library", id: string): Promise<CapturedReceipt | null> {
  const perm = source === "camera" ? await ImagePicker.requestCameraPermissionsAsync() : await ImagePicker.requestMediaLibraryPermissionsAsync();
  if (!perm.granted) throw new ReceiptPermissionError("Sin permiso para usar la cámara o la galería. Puedes activarlo en los ajustes del teléfono.");
  const opts: ImagePicker.ImagePickerOptions = { mediaTypes: ["images"], quality: 0.6, allowsEditing: false, exif: false };
  const res = source === "camera" ? await ImagePicker.launchCameraAsync(opts) : await ImagePicker.launchImageLibraryAsync(opts);
  if (res.canceled || !res.assets?.length) return null;
  const asset = res.assets[0];
  const mime = asset.mimeType === "image/png" ? "image/png" : "image/jpeg";
  return persist(asset.uri, mime, id);
}
