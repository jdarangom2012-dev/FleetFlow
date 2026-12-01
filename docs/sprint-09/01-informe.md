# Sprint 09 — Informe de entrega: gasto por voz y lectura de facturas

Fecha: 2026-11-30 · Estado: **listo para revisión de Juan; falta probar voces, ruido y facturas reales**. Git local, sin push, sin despliegue y sin servicios de pago. `CLAUDE.md` y el documento 06 no se modificaron.

## Resultado
- **Voz**: el conductor graba hasta 60 s y recibe una propuesta de gasto.
- **Factura**: toma la foto y la propuesta llega con valor, categoría, proveedor, fecha y combustible. La foto queda como comprobante.
- **Siempre confirma la persona.** Lo dudoso llega vacío y con opciones.
- **Sin conexión** queda en cola. Sin cuota o sin motor, el registro manual sigue igual.
- **Motores propios y gratuitos**: la voz y las facturas no salen del servidor. Solo Inteligente AI.

## Medición con material ficticio
Voz sintética de Windows (español de España) y facturas dibujadas, en el computador de Juan. Son 10 frases y 6 facturas por condición: **muestra pequeña, y los ajustes se hicieron con ella**.

| Prueba | Propuestas completas | Valores errados propuestos | Proceso |
|---|---|---|---|
| Factura limpia | 6 de 6 | 0 | 1,7 s por página |
| Factura como foto | 6 de 6 | 0 | 1,7 s |
| Factura gastada | 6 de 6 | 0 | 1,2 a 1,9 s |
| Voz limpia | 5 de 10 | 0 | 1,4 s por segundo de audio |
| Voz con ruido | 5 de 10 | 0 | 1,1 s |
| Voz con ruido fuerte | 3 de 10 | 0 | 1,4 s |

«Completa» es valor y categoría correctos sin tocar nada; en las demás, el valor llega como opción o falta la categoría. Antes del ajuste la voz con ruido fuerte proponía **3 valores errados**; por eso se prefirió que pregunte. Se repite con `docs/herramientas/medir_ia.py`.

## Verificado en el emulador
Factura leída con el motor real, revisada y confirmada como gasto pendiente, con su comprobante. Grabación de 60 s que se detiene sola, se envía y, al ser silencio, responde «No se entendió nada». Al salir de la app el micrófono se cierra. Una frase sintética por la API dio el valor y la categoría correctos.

## Errores encontrados y corregidos
1. Salir de la app mientras se grababa dejaba el micrófono abierto unos segundos.
2. La librería de audio más reciente no es compatible con el motor de voz: se fijó una versión anterior.
3. Cifras mal oídas («ochenta ciento cuarenta mil mil») se sumaban; ahora no forman un número.

## Pruebas y evidencias
| Suite | Resultado |
|---|---|
| Backend | **567 en verde**, 115 nuevas |
| App (Jest) | **97 en verde**, 15 nuevas, y 1 omitida |
| Navegador (Playwright) | **45 en verde**, 2 nuevas. En la corrida completa falló 1: el sistema impidió, como debe, mandar al taller un vehículo que tiene en curso el servicio de la prueba de GPS. La prueba ahora usa otro vehículo y pasa |
| Capturas reales | 8 en `evidencias/`, en la sección 13 del manual |

## Decisiones (ADR-028)
Extracción con reglas, sin modelo de lenguaje. Modelos fijados por revisión y SHA-256, fuera de Git.

## Límites
- **Sin medir con personas, acento paisa, ruido de carretera ni facturas reales.** Requiere material con autorización; es parte del piloto.
- La voz usa más de un segundo de CPU por segundo de audio en este equipo. **Las cuotas siguen sin dimensionar** hasta medir en el servidor real.
- La cuota de OCR de demostración (30 por vehículo) es un ejemplo, no una decisión comercial.
- Finanzas aún no lee facturas desde el panel.
- En desarrollo el trabajo corre dentro de la solicitud; en producción, en un proceso aparte (Celery).
- Los textos legales de consentimiento y la retención de 7 días necesitan revisión jurídica (Ley 1581).
- iOS se compila después en la Mac.
