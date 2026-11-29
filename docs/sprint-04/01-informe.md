# Sprint 04 — Informe de entrega: gastos, anticipos, liquidaciones y comprobantes

Fecha: 2026-11-29 · Estado: **listo para revisión de Juan**. Git local, sin push ni despliegue ni servicios de pago.

## Resultado
- **Gastos con reglas de dinero en la base de datos.**
  - Valor entero en COP, mayor que 0. Un gasto aprobado no se edita: un trigger de PostgreSQL lo impide aunque se salte la aplicación.
  - Si hay un error, el gasto se reversa (anula) y se reemplaza. Rechazar y anular exigen motivo.
  - Nadie aprueba sus propios gastos.
- **Combustible.** Exige tipo (ACPM, gasolina corriente, extra o gas natural), cantidad en galones o litros, y odómetro. "Tanque lleno" es opcional.
- **Comprobantes.**
  - La foto se toma con la cámara o se elige de la galería, sin conexión, y se guarda en el almacenamiento privado de la app con su SHA-256.
  - Al volver la red se sube a través del backend. El servidor verifica el tipo real del archivo (JPEG, PNG o PDF), el tamaño (10 MB como máximo) y el hash.
  - El archivo se guarda en un almacenamiento compatible con S3 y solo se descarga con permiso. Si el gasto es de otra empresa o de otro conductor, la respuesta es 404.
- **Posibles duplicados.** Mismo vehículo, valor, categoría y día: se marcan para revisión y nunca se borran automáticamente.
- **Anticipos y liquidaciones.**
  - Saldo = anticipos − gastos aprobados. Si es positivo, el conductor devuelve; si es negativo, la empresa reembolsa.
  - No se cierra una liquidación con gastos pendientes del periodo, y cada gasto entra en una sola liquidación activa.
  - Doble control: quien aprobó todos los gastos no puede cerrar la liquidación solo.
- **App.**
  - Pestaña "Gastos" con el saldo estimado y una lista con estados: pendiente de envío, pendiente de aprobación, aprobado, rechazado (con el motivo) o anulado.
  - Formulario de registro con ayudas "?".
  - El centro de sincronización muestra las fotos que faltan por subir y el motivo del último intento.
- **Panel.** Gastos por aprobar (filtros, comprobante, alerta de duplicado, aprobar, rechazar y reversar), anticipos y liquidaciones con vista previa del saldo y cierre.

## Errores encontrados en las pruebas reales y corregidos
Las pruebas automáticas pasaban. Estos tres errores aparecieron al usar el APK en el emulador y el panel en el navegador:
1. **El formulario se borraba al volver de la cámara o la galería.** Volver a la app dispara una sincronización, y la pantalla se volvía a montar. Ahora los formularios (gasto, novedad e inspección) no se reinician.
2. **La foto nunca salía del teléfono.** Desde el SDK 52, Expo reemplaza el `fetch` global por uno que no acepta el formato `{uri}` de React Native en FormData, y la petición fallaba antes de salir. Ahora la foto se adjunta como Blob con el `File` de expo-file-system (ADR-023). Hay una prueba que lo cubre.
3. **Las fechas del panel se veían vacías** en liquidaciones, conductores y servicios. Django las escribía como dd/mm/aaaa y el campo del navegador exige aaaa-mm-dd. Ahora se usa el formato ISO, con su prueba.

Además, la app ahora muestra cantidades y kilómetros en formato colombiano ("8,5 gal" y "45.300 km"); antes "8.500 gal" se podía leer como ocho mil quinientos.

## Pruebas y evidencias
| Suite | Resultado |
|---|---|
| Backend (pytest, PostgreSQL real) | **182 en verde**. Incluye 14 de gastos (dinero, estados, autoaprobación, archivos, aislamiento A↔B también en archivos, reintento sin duplicar, conflicto de edición, duplicados, liquidaciones con saldo positivo y negativo, doble control), 3 del panel de finanzas y RLS forzada en las 8 tablas nuevas. Lint limpio |
| App (Jest) | **50 en verde**. 9 nuevas: dinero, validación de combustible, gasto y outbox en una transacción, orden gasto → foto, reintento y rechazo 4xx de la foto, pull que no pisa cambios locales, saldo estimado, formatos y subida multipart con Blob |
| E2E web (Playwright) | **19 en verde**, 2 nuevas de finanzas. Comprueban que la foto subida desde la app se descarga como JPEG real |
| Emulador Android (APK nuevo) | Combustible registrado **sin señal** con foto → pendiente de envío → al volver la red, gasto y foto en el servidor (foto VERIFICADO en S3, hash igual) → aprobado en el panel, con el duplicado rechazado con motivo → el conductor ve los estados, el motivo y el saldo de $330.000. La liquidación del servidor da el mismo saldo |
| Capturas reales | 8 en `evidencias/`, incluidas en la sección 8 del manual |

## Decisiones (ADR-023)
- **S3 en desarrollo: SeaweedFS** (código abierto, versión 4.55 fijada por digest). Las imágenes de MinIO no se pudieron descargar en este equipo. En producción sigue siendo Azure Blob o un S3 compatible. `manage.py preparar_almacenamiento` crea el bucket privado.
- **Las fotos se suben a través del backend**, no con URLs prefirmadas, para que ningún archivo llegue al bucket sin validar.
- **Estados.** Como no los definiste, se usan los propuestos en el Sprint 00:
  - Gasto: PENDIENTE, APROBADO, RECHAZADO, ANULADO.
  - Anticipo: ENTREGADO, EN_LIQUIDACION, LIQUIDADO, ANULADO.
  - Liquidación: ABIERTA, EN_REVISION, CERRADA, ANULADA.

## Pendientes y riesgos
- **Antimalware (ClamAV)** antes de marcar un archivo como verificado: requiere un servicio adicional. Lo propondré antes de producción.
- **Retención y borrado de comprobantes**: depende de la política legal que se defina.
- **Voz y OCR de facturas**: Sprint 07. **Exportar a Excel y dashboard financiero**: Sprint 05.
- **Cámara en teléfono físico**: probada en el emulador con la galería; la prueba en un teléfono real sigue pendiente para el Sprint 06, junto con el GPS.
