import { useState } from "react";
import { ScrollView, Text } from "react-native";

import type { SqlDb } from "../../db/types";
import { Button, Choice, Field, Screen } from "../../ui/components";
import { useTheme } from "../../ui/theme";
import { activeServiceId } from "../tracking/queue";
import { addPhoto, createIncident, MAX_PHOTOS, type CapturedPhoto, INCIDENT_TYPES, SEVERITIES, ValidationError, type IncidentType, type Severity } from "./repository";

export function IncidentForm({ db, newId, onSaved, onCancel, capture }: { db: SqlDb; newId: () => string; capture?: (source: "camera" | "library", id: string) => Promise<CapturedPhoto | null>; onSaved: () => void; onCancel: () => void }) {
  const { c } = useTheme();
  const [type, setType] = useState<IncidentType | null>(null);
  const [severity, setSeverity] = useState<Severity | null>("MEDIA");
  const [description, setDescription] = useState("");
  const [photos, setPhotos] = useState<CapturedPhoto[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const save = () => {
    try {
      const inc = createIncident(db, { type: type as IncidentType, severity: severity as Severity, description }, { newId });
      for (const p of photos) addPhoto(db, inc.id, p, { newId });
      onSaved();
    } catch (e) {
      if (e instanceof ValidationError) setErrors(e.fields);
      else throw e;
    }
  };

  const take = async (source: "camera" | "library") => {
    setNotice(null);
    try {
      const p = await capture!(source, newId());
      if (p) setPhotos((xs) => (xs.length < MAX_PHOTOS ? [...xs, p] : xs));
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "No se pudo tomar la foto.");
    }
  };

  return (
    <Screen title="Reportar novedad">
      <ScrollView keyboardShouldPersistTaps="handled">
        <Text style={{ color: c["text-muted"], marginBottom: 12 }}>Regístrala con el vehículo detenido. Se guarda en el teléfono aunque no tengas señal.</Text>
        <Choice
          label="Tipo"
          help="Qué pasó: falla mecánica, accidente, problema en la vía, novedad con un pasajero u otra."
          options={INCIDENT_TYPES}
          value={type}
          onChange={setType}
          error={errors.type}
        />
        <Choice
          label="Gravedad"
          help="Crítica: impide seguir o hay riesgo para personas. Alta: requiere atención hoy. Media o baja: puede esperar."
          options={SEVERITIES}
          value={severity}
          onChange={setSeverity}
          error={errors.severity}
        />
        <Field
          label="Descripción"
          help="Cuenta brevemente qué ocurrió y dónde. Ejemplo: ruido en el freno delantero al bajar por Las Palmas."
          value={description}
          onChangeText={setDescription}
          multiline
          maxLength={1000}
          error={errors.description}
          testID="incident-description"
        />
        {activeServiceId(db) ? <Text style={{ color: c["text-muted"], marginBottom: 8 }}>Se vincula a tu servicio en curso.</Text> : null}
        {capture && photos.length < MAX_PHOTOS ? (
          <>
            <Button label="Tomar foto" kind="secondary" onPress={() => take("camera")} testID="incident-photo" />
            <Button label="Elegir de la galería" kind="secondary" onPress={() => take("library")} />
          </>
        ) : null}
        {photos.length ? <Text style={{ color: c.success, fontWeight: "600", marginBottom: 8 }}>📷 {photos.length} foto{photos.length === 1 ? "" : "s"} (se suben cuando haya señal)</Text> : null}
        {notice ? <Text accessibilityRole="alert" style={{ color: c.error, marginBottom: 8 }}>{notice}</Text> : null}
        <Button label="Guardar novedad" onPress={save} testID="incident-save" />
        <Button label="Cancelar" kind="secondary" onPress={onCancel} />
      </ScrollView>
    </Screen>
  );
}
