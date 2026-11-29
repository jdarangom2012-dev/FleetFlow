# Sprint 04 — Plan: gastos, anticipos, liquidaciones y comprobantes

Inicio: 2026-11-29 · Aprobación del arranque: Juan, 2026-11-29. Como Juan no definió otros estados, se usan los propuestos en `sprint-00/01-modelo-datos.md`.

| # | Historia | Criterio de aceptación |
|---|---|---|
| S4-01 | Categorías | Combustible, peajes, alimentación, parqueadero, hospedaje, lavado, lubricantes, repuestos y otros. Cada categoría indica si exige comprobante y desde qué valor |
| S4-02 | Gasto | Valor entero en COP mayor que 0; fecha original; vehículo; conductor; servicio opcional; proveedor; notas. Combustible exige tipo, cantidad y unidad (galones o litros) y odómetro; tanque lleno es opcional |
| S4-03 | Estados | BORRADOR (solo en el teléfono) → PENDIENTE → APROBADO / RECHAZADO; APROBADO → ANULADO por reverso. Rechazar y anular exigen motivo. Un gasto aprobado no se edita: se reversa y se reemplaza. Nadie aprueba sus propios gastos |
| S4-04 | Comprobantes | Carga a través del backend con verificación de tamaño (máx. 10 MB), tipo real (JPEG, PNG o PDF según la firma del archivo) y SHA-256. Almacenamiento compatible con S3 (SeaweedFS en desarrollo, ADR-023). Descarga solo con permiso. La evidencia se marca verificada solo después de confirmar el archivo |
| S4-05 | Duplicados | Mismo vehículo, valor, categoría y día → se marca "posible duplicado" para revisión; nunca se borra automáticamente |
| S4-06 | Anticipos | Estados ENTREGADO → EN_LIQUIDACION → LIQUIDADO, o ANULADO. El anticipo no cuenta como costo |
| S4-07 | Liquidación | Estados ABIERTA → EN_REVISION → CERRADA, o ANULADA. Saldo = anticipos entregados − gastos aprobados; si es negativo, la empresa reembolsa. No se cierra con gastos pendientes del periodo. Un gasto pertenece a una sola liquidación activa. Con doble control, quien aprobó todos los gastos no puede cerrarla solo |
| S4-08 | Sincronización | El gasto se crea y edita sin conexión. En dinero nunca gana la última escritura: si la versión base no coincide, queda en conflicto para revisión. El comprobante se sube cuando hay red, con reintentos |
| S4-09 | Panel | Gastos por aprobar (con filtros y comprobante), anticipos, liquidaciones con saldo y cierre. Ayudas "?" |
| S4-10 | App | Registrar gasto y combustible sin red, foto del comprobante, lista con estados y saldo del conductor |
| S4-11 | Pruebas | Reglas de dinero, estados, autoaprobación, aislamiento A↔B (también en archivos), reintento sin duplicar, conflicto de edición, duplicados y cierre de liquidación |

Fuera de alcance:
- Voz y OCR (Sprint 07).
- Exportación a Excel y dashboard financiero (Sprint 05).
- Escaneo antimalware: requiere un servicio como ClamAV; queda documentado como pendiente.
