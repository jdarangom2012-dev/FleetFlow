import { useState } from "react";
import { ScrollView, Text } from "react-native";

import type { SqlDb } from "../../db/types";
import { Button, Choice, Field, Screen } from "../../ui/components";
import { useTheme } from "../../ui/theme";
import { createIncident, INCIDENT_TYPES, SEVERITIES, ValidationError, type IncidentType, type Severity } from "./repository";

export function IncidentForm({ db, newId, onSaved, onCancel }: { db: SqlDb; newId: () => string; onSaved: () => void; onCancel: () => void }) {
  const { c } = useTheme();
  const [type, setType] = useState<IncidentType | null>(null);
  const [severity, setSeverity] = useState<Severity | null>("MEDIA");
  const [description, setDescription] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});

  const save = () => {
    try {
      createIncident(db, { type: type as IncidentType, severity: severity as Severity, description }, { newId });
      onSaved();
    } catch (e) {
      if (e instanceof ValidationError) setErrors(e.fields);
      else throw e;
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
        <Button label="Guardar novedad" onPress={save} testID="incident-save" />
        <Button label="Cancelar" kind="secondary" onPress={onCancel} />
      </ScrollView>
    </Screen>
  );
}
