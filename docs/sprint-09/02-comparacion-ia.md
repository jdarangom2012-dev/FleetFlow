# Opciones de voz y lectura de facturas

Consultado el 2026-11-30 en la web. Los precios salen de terceros o de respuestas comunitarias, no de las tarifas oficiales, y varios se contradicen: **hay que cotizar antes de contratar**. No se contrató ni activó nada.

## Voz
| Opción | Costo por uso | A favor | En contra |
|---|---|---|---|
| **faster-whisper `small` en servidor propio** | 0 | El audio no sale de NautilusTech; sin contrato | Usa CPU y memoria; la calidad con acento y ruido hay que medirla |
| Deepgram Nova-3 | ~US$0,0043 a 0,005 por minuto (tercero) | Rápido | Audio a un tercero; contrato |
| Google Speech-to-Text V2 | ~US$0,016 por minuto; lote ~0,003 (tercero) | Maduro | Audio a un tercero |
| OpenAI | ~US$0,003 a 0,017 por minuto (fuentes contradictorias) | Buena calidad general | Audio a un tercero |
| Dictado del teléfono | 0 | Sin servidor | Según la marca, el audio va a Google o Apple; requiere validar en cada equipo |

## Lectura de facturas
| Opción | Costo por uso | A favor | En contra |
|---|---|---|---|
| **RapidOCR con PP-OCRv5 latino en servidor propio** | 0 | Modelos Apache 2.0, español incluido | Lee texto; los campos los saca nuestra extracción |
| Tesseract | 0 | Conocido | Se instala aparte; suele rendir menos en fotos (sin verificar) |
| Azure Document Intelligence (recibos) | ~US$10 por 1.000 páginas (respuesta comunitaria) | Devuelve campos | Documentos a un tercero; contrato |
| Google Document AI | Sin dato confiable | | Por cotizar |

## Extracción
Reglas propias en español de Colombia, sin modelo de lenguaje: costo cero, resultado explicable y sin riesgo de que una factura dé instrucciones. Un LLM queda detrás del mismo adaptador, sin activar.

## Recomendación
Motores propios y gratuitos. Cubren las reglas del proyecto (código abierto, sin servicios de pago) y evitan enviar voz y facturas a terceros. El costo pasa a ser servidor: **hay que medir segundos de CPU por minuto y por página antes de fijar las cuotas**.

Fuentes: [PP-OCRv5 ONNX](https://huggingface.co/monkt/paddleocr-onnx) · [faster-whisper](https://github.com/SYSTRAN/faster-whisper) · [precios de voz](https://tech-insider.org/speech-to-text-api-comparison-2026/) · [Telnyx](https://telnyx.com/pricing/speech-to-text) · [Azure](https://learn.microsoft.com/en-us/answers/a/12439288)
