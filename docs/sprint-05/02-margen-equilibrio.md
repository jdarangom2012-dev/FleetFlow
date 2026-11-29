# Margen y punto de equilibrio con los precios del documento 06

Generado con `docs/herramientas/margen_equilibrio.py`. **Son estimaciones sobre supuestos, no cotizaciones**: solo los precios de Google son de tarifa publicada; nube, voz, OCR, soporte, pasarela (3,5 %) y el costo fijo ($45.000.000 al mes) vienen del documento de estrategia de precios y están por confirmar. Antes de impuestos y sin descuento anual.

## Resultado
Con la mezcla que ya se usaba (30 % Esencial, 55 % Profesional, 15 % Inteligente AI), cada vehículo deja $17.241 al mes (60,5 % de margen bruto) y el equilibrio pasa de unos 1.700 a **unos 2.611 vehículos**. Los precios siguen sin cerrarse hasta que decidas con estos números.

## Margen por plan
| Plan | Precio | Costo variable | Margen | Margen bruto | Equilibrio si todos fueran de ese plan |
|---|---:|---:|---:|---:|---:|
| Esencial | $15.000 | $5.035 | $9.965 | 66,4 % | 4.516 vehículos |
| Profesional | $30.000 | $11.540 | $18.460 | 61,5 % | 2.438 vehículos |
| Inteligente AI | $50.000 | $22.680 | $27.320 | 54,6 % | 1.648 vehículos |

Costos de cada plan (COP por vehículo al mes, sin pasarela):

| Concepto | Esencial | Profesional | Inteligente AI |
|---|---:|---:|---:|
| Nube | $2.050 | $2.460 | $3.280 |
| GPS propio | $0 | $1.230 | $1.640 |
| Google Maps | $0 | $2.700 | $3.300 |
| Voz | $0 | $0 | $1.640 |
| OCR | $0 | $0 | $3.690 |
| Soporte | $2.460 | $4.100 | $7.380 |

## Equilibrio según la mezcla de planes
«Con descuento» supone empresas de 15 vehículos y los tramos marginales propuestos activos (2,0 % de descuento efectivo).

| Mezcla (Esencial / Profesional / Inteligente AI) | Ingreso por vehículo | Margen bruto | Equilibrio | Con descuento |
|---|---:|---:|---:|---:|
| Supuesto anterior (30/55/15) | $28.500 | 60,5 % | 2.611 | 2.697 |
| Más Esencial (60/35/5) | $22.000 | 62,8 % | 3.260 | 3.363 |
| Todo Esencial | $15.000 | 66,4 % | 4.516 | 4.651 |
| Todo Profesional | $30.000 | 61,5 % | 2.438 | 2.517 |
| Todo Inteligente AI | $50.000 | 54,6 % | 1.648 | 1.708 |

## Qué más lo mueve (mezcla 30/55/15)
| Escenario | Margen bruto | Equilibrio |
|---|---:|---:|
| Base | 60,5 % | 2.611 |
| Se duplica el uso de voz y OCR | 57,7 % | 2.738 |
| Se duplica el uso de Google Maps | 53,5 % | 2.949 |
| El soporte cuesta la mitad | 67,7 % | 2.333 |
| El soporte cuesta el doble | 46,1 % | 3.425 |

Con un costo fijo distinto, el equilibrio cambia en proporción: cada $10.000.000 menos al mes son unos 580 vehículos menos.

## Lo que estos números no incluyen
- **Asistente, anomalías y reportes inteligentes** del plan Inteligente AI: no hay costo estimado. Su margen real será menor que el de la tabla; las cuotas se definen cuando se midan.
- **Implementación y capacitación gratuitas** y los **30 días de prueba** del documento 06: son costo de adquisición, no están en el margen.
- **Impuestos**, cartera que no se paga y el costo de adquirir clientes.
- **Cuotas gratis de Google**: al principio el costo real de mapas es casi cero, así que el margen inicial es mejor que el de la tabla.

## Comparación con el análisis anterior
El 66 % y los 1.700 vehículos salían de otros precios (25.000 / 49.000 / 75.000), con voz y OCR dentro de Profesional y un 12 % promedio de descuento. No son comparables uno a uno, pero el cambio principal es el ingreso: de $40.200 por vehículo (ya con descuento) a $28.500 (sin descuento).
