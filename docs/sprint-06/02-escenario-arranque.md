# Escenario de arranque pequeño en Medellín: costos, margen y equilibrio

Generado con `docs/herramientas/escenario_arranque.py`. Juan delegó estos supuestos el 2026-11-30. **Los precios siguen siendo provisionales** hasta tener cifras reales.

## Recomendación
Para arrancar, usa un costo fijo de **$16.344.000 al mes**: el fundador, una persona de soporte e implementación, y los gastos básicos. Con los precios del documento 06 y la mezcla 30/55/15, el equilibrio queda en **766 vehículos**, por ejemplo 52 empresas de 15. Al contratar la segunda persona de soporte vuelve a perder un poco, y desde **923 vehículos** ya no. Con el supuesto anterior de $45.000.000 eran 2.611 (aquel cálculo cobraba el soporte por vehículo, así que no es idéntico).

Los precios del documento 06 son viables con un equipo pequeño, pero hay que financiar el camino: con 100 vehículos se pierden $14.209.950 al mes y con 300, $9.941.850. El piloto conviene hacerlo con el costo de «Solo fundador».

## Costos fijos por escenario (COP al mes)
| Concepto | Solo fundador | Arranque pequeño (recomendado) | Con un desarrollador |
|---|---:|---:|---:|
| Fundador (retiro mensual) | $4.000.000 | $6.000.000 | $7.000.000 |
| Nube base, dominio y correo | $900.000 | $1.200.000 | $1.500.000 |
| Herramientas de desarrollo | $600.000 | $800.000 | $1.200.000 |
| Contador y legal | $700.000 | $1.000.000 | $1.200.000 |
| Mercadeo | $800.000 | $1.500.000 | $2.500.000 |
| Comisiones y ventas | $0 | $1.500.000 | $2.500.000 |
| Imprevistos | $0 | $1.000.000 | $1.500.000 |
| Desarrollador (3.500.000 + carga) | $0 | $0 | $5.320.000 |
| Soporte: $3.344.000 por persona | $0 | $3.344.000 | $3.344.000 |
| **Total al arrancar** | **$7.000.000** | **$16.344.000** | **$26.064.000** |
| **Equilibrio (vehículos)** | **329** | **766** | **1.379** |
| Sin volver a perder al crecer el soporte, desde | 329 | 923 | 1.379 |

En «Solo fundador», el fundador atiende el soporte: sirve para el piloto, no para crecer. En los otros, hay una persona de soporte por cada 800 vehículos.

## Margen por plan, sin el soporte
| Plan | Precio | Costo variable (con pasarela) | Margen | Margen bruto |
|---|---:|---:|---:|---:|
| Esencial | $15.000 | $2.575 | $12.425 | 82,8 % |
| Profesional | $30.000 | $7.440 | $22.560 | 75,2 % |
| Inteligente AI | $50.000 | $15.300 | $34.700 | 69,4 % |
| Mezcla 30/55/15 | $28.500 | $7.160 | $21.341 | 74,9 % |

Este margen es más alto que el 60,5 % del Sprint 05 porque el soporte ahora está en los costos fijos. No es que se gane más.

## Resultado mensual del escenario recomendado
| Vehículos | Ingreso | Costo fijo con soporte | Resultado |
|---:|---:|---:|---:|
| 100 | $2.850.000 | $16.344.000 | −$14.209.950 |
| 200 | $5.700.000 | $16.344.000 | −$12.075.900 |
| 300 | $8.550.000 | $16.344.000 | −$9.941.850 |
| 500 | $14.250.000 | $16.344.000 | −$5.673.750 |
| 800 | $22.800.000 | $16.344.000 | $728.400 |
| 1.000 | $28.500.000 | $19.688.000 | $1.652.500 |
| 1.500 | $42.750.000 | $19.688.000 | $12.322.750 |

## Qué más mueve el equilibrio (escenario recomendado)
| Cambio | Equilibrio |
|---|---:|
| Más Esencial (60/35/5) | 1.153 |
| Todo Esencial | 1.585 |
| Todo Profesional | 725 |
| Los costos variables se duplican | 1.298 |
| Cada $5.000.000 más de costo fijo | +235 |

## Supuestos y de dónde salen
| Supuesto | Valor | Origen |
|---|---|---|
| Salario mínimo 2026 | $1.750.905 + $249.095 de auxilio | [Decreto 1470 de 2025](https://cancilleria.gov.co/normograma/compilacion/docs/decreto_1470_2025.htm). Hubo reportes de una suspensión provisional: confirmar antes de liquidar nómina |
| Salario de soporte | $2.200.000 | Anuncios de Medellín entre 1,75 y 2,5 millones ([ejemplo](https://www.elempleo.com/co/ofertas-trabajo/analista-de-mesa-de-ayuda-soporte-nivel-1-sistema-pos-medellin-1886738301)); son avisos, no una encuesta |
| Salario de desarrollador | $3.500.000 | Un aviso de [backend Python](https://www.magneto365.com/co/empleos/desarrolladora-backend-python-area-de-tecnologia-1626527884-1-932977). Muestra muy pequeña |
| Carga sobre el salario | 1.52× | **Supuesto mío**: confírmalo con tu contador |
| Vehículos por persona de soporte | 800 | **Supuesto mío**: se mide en el piloto |
| Pasarela | 3,5 % | Redondeo conservador del [2,65 % + $700 + IVA](https://www.bancolombia.com/pagos/datafono) que se publica para Wompi. Con transferencia directa sería casi cero |
| Retiro del fundador, mercadeo, contador, ventas e imprevistos | Ver la tabla | **Supuestos míos** |
| Nube, GPS, mapas, voz y OCR por vehículo | Iguales al Sprint 05 | Documento de estrategia de precios; solo Google es tarifa publicada |

No se incluyen impuestos, la prueba de 30 días, la capacitación gratuita, cartera sin pagar, ni el asistente, las anomalías y los reportes inteligentes del plan Inteligente AI.

## Qué dato real cambia más la respuesta
1. Cuánto necesita retirar el fundador y si habrá un desarrollador contratado.
2. Cuántos vehículos atiende una persona de soporte (se mide en el piloto).
3. Cuántos clientes eligen Esencial: su margen por vehículo es menos de la mitad del de Inteligente AI.
