# Sprint 09 — Plan: gasto por voz y lectura de facturas

Inicio: 2026-11-30 (hora de Colombia). Aprobación: Juan ("apruebo el Sprint 09"). Se guarda por partes.

| # | Historia | Criterio de aceptación |
|---|---|---|
| S9-01 | Adaptadores | Voz, lectura de imagen y extracción son piezas separadas. Cambiar de motor es configuración. Sin motor, la captura manual sigue igual |
| S9-02 | Trabajo de IA | Asíncrono, idempotente, con estado, reintento y tiempo límite. Solo el dueño del trabajo lo ve |
| S9-03 | Cuotas | Minutos y páginas por plan con `consume_quota`. Al agotarse se pausa la IA, no el registro manual. Un fallo del motor no consume |
| S9-04 | Extracción | Reglas propias es-CO, sin LLM: valor, categoría, cantidad, odómetro, proveedor y fecha. Campo no encontrado queda vacío; nunca se inventa |
| S9-05 | Confirmación | Nada se contabiliza sin que el conductor confirme. El gasto guarda su origen (VOZ u OCR) |
| S9-06 | App | Grabar hasta 60 s o fotografiar, sin conexión quedan en cola. Aviso de usarlo estacionado |
| S9-07 | Privacidad | Audio privado, borrado 7 días después de confirmar (Ajustes). Consentimiento antes del primer uso |
| S9-08 | Seguridad | El texto leído es dato: una factura no puede dar órdenes al sistema. Tipo real y tamaño verificados |
| S9-09 | Planes | VOICE y OCR solo Inteligente AI; según matriz RBAC |
| S9-10 | Pruebas | Montos ambiguos, aislamiento, cuotas, reintentos, archivos maliciosos, navegador y emulador |

Fuera de alcance: asistente y anomalías (Sprint 10), proveedores de pago, reconocimiento continuo mientras se conduce.
