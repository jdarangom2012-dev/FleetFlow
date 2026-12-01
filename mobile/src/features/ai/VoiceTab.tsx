/** Grabación nativa (expo-audio). El audio se copia al almacenamiento privado de la app y se calcula su SHA-256. */
import { IOSOutputFormat, AudioQuality, requestRecordingPermissionsAsync, setAudioModeAsync, useAudioRecorder, type RecordingOptions } from "expo-audio";
import { Directory, File, Paths } from "expo-file-system";
import { useMemo } from "react";

import type { SqlDb } from "../../db/types";
import { VoiceScreen, type Recorder } from "./screens";

// Mono y 64 kbps: 60 segundos ocupan unos 500 KB.
const OPTIONS: RecordingOptions = {
  extension: ".m4a",
  sampleRate: 16000,
  numberOfChannels: 1,
  bitRate: 64000,
  android: { outputFormat: "mpeg4", audioEncoder: "aac" },
  ios: { outputFormat: IOSOutputFormat.MPEG4AAC, audioQuality: AudioQuality.HIGH, linearPCMBitDepth: 16, linearPCMIsBigEndian: false, linearPCMIsFloat: false },
  web: {},
};

export function VoiceTab({ db, newId, onSaved, onCancel }: { db: SqlDb; newId: () => string; onSaved: () => void; onCancel: () => void }) {
  const native = useAudioRecorder(OPTIONS);
  const recorder = useMemo<Recorder>(
    () => ({
      async start() {
        const p = await requestRecordingPermissionsAsync();
        if (!p.granted) throw new Error("Sin permiso para usar el micrófono. Puedes activarlo en los ajustes del teléfono.");
        await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
        await native.prepareToRecordAsync();
        native.record();
      },
      async stop(id) {
        await native.stop();
        await setAudioModeAsync({ allowsRecording: false });
        if (!native.uri) return null;
        const dir = new Directory(Paths.document, "voz");
        if (!dir.exists) dir.create({ intermediates: true });
        const dest = new File(dir, `${id}.m4a`);
        const source = new File(native.uri);
        await source.copy(dest);
        source.delete(); // no queda copia en la caché
        return { localUri: dest.uri, sha256: (await dest.digest("SHA-256")).toLowerCase(), mime: "audio/mp4" };
      },
      async cancel() {
        await native.stop();
        await setAudioModeAsync({ allowsRecording: false });
      },
    }),
    [native],
  );
  return <VoiceScreen db={db} newId={newId} recorder={recorder} onSaved={onSaved} onCancel={onCancel} />;
}
