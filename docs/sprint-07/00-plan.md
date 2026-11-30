# Sprint 07 — Plan: GPS, mapa, historial, geocercas y alertas de velocidad

Inicio: 2026-11-29 (hora de Colombia) · Aprobación: Juan ("Apruebo"; MapLibre primero: "Si claro lo que recomiendes"; tiene celular Android para probar).

| # | Historia | Criterio de aceptación |
|---|---|---|
| S7-01 | Captura | Solo en un servicio en curso, con consentimiento y plan con GPS; pantalla apagada; notificación visible |
| S7-02 | Sin conexión | Nada se pierde hasta 20.000 posiciones; lotes; reintento sin duplicar; no frena la otra sincronización |
| S7-03 | Recepción | Idempotente; solo viajes propios; coordenadas y fechas validadas; aislamiento por empresa |
| S7-04 | Mapa en vivo | WebSocket autorizado, respaldo por sondeo, estados reciente, atrasado y sin señal |
| S7-05 | Historial | Por vehículo y día, auditado, con retención |
| S7-06 | Geocercas | Crear, activar y eliminar; entrada y salida sin rebotes |
| S7-07 | Velocidad | Alerta sostenida, general o por zona; nunca sanción |
| S7-08 | Planes y roles | Desde Profesional; Financiero y conductor no ven el mapa |
| S7-09 | Pruebas | Aislamiento, concurrencia, WebSocket, navegador, emulador y celular físico (Juan) |

Fuera de alcance: Google Maps, mapa en la app, seguimiento para pasajeros (Sprint 10), iOS (en la Mac).
