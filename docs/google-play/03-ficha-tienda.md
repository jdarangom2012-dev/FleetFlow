# Ficha de la tienda (español de Colombia, es-419)

Textos listos para copiar en Play Console > **Hacer crecer los usuarios > Presencia en la tienda > Ficha principal**.
El nombre y los precios siguen siendo propuestas (CLAUDE.md); la ficha no muestra precios.

## Datos de la app

| Campo | Valor |
|---|---|
| Nombre de la app (máx. 30) | `FleetFlow AI` |
| Idioma predeterminado | Español (Latinoamérica) – es-419 |
| App o juego | App |
| Gratis o pagada | Gratis (el cobro es por suscripción de la empresa, fuera de la app) |
| Categoría | Economía (es la categoría «Business» de Google en la consola en español) |
| Etiquetas | Gestión de flotas, Productividad, Transporte |
| Correo de contacto | admin@nautilustech.app |
| Sitio web | `https://fleetflow.52-165-89-25.nip.io/` (cambiar cuando haya dominio) |
| Política de privacidad | `https://fleetflow.52-165-89-25.nip.io/privacidad/` |

## Descripción breve (máx. 80 caracteres)

```
Servicios, gastos y recorridos de tu flota, desde el celular y aun sin señal.
```
(77 caracteres)

## Descripción completa (máx. 4.000 caracteres)

```
FleetFlow AI es la app para conductores y personal de empresas de transporte que usan la plataforma FleetFlow AI de NautilusTech. Tu empresa te entrega el usuario y la contraseña; no hay registro público.

TUS SERVICIOS DEL DÍA
• Mira los servicios asignados: hora, recogida, destino, pasajeros y vehículo.
• Marca cada etapa: en camino, recogido y finalizado.
• Haz la inspección del vehículo antes de salir.

GASTOS SIN PAPELEO
• Registra combustible, peajes, parqueaderos, alimentación, viáticos y otros gastos.
• Toma la foto de la factura o el recibo y queda como soporte.
• Dicta el gasto con tu voz: «tanqueé ocho galones de ACPM por ciento veinte mil pesos». La app llena el formulario y tú lo revisas antes de guardar.

FUNCIONA SIN SEÑAL
• Todo lo que registras se guarda cifrado en el celular.
• Cuando vuelve la conexión se envía solo, sin duplicados.

RECORRIDO DURANTE EL SERVICIO
• Con tu autorización, la app registra la ubicación del vehículo solo mientras tienes un servicio en curso, incluso con la pantalla apagada, y muestra una notificación mientras está activa.
• Se apaga sola al finalizar el servicio. Antes y después del servicio no se captura ubicación.

NOVEDADES Y DOCUMENTOS
• Reporta fallas mecánicas, accidentes o problemas en la vía con foto.
• Consulta los vencimientos de documentos del vehículo.

SEGURA Y PRIVADA
• Comunicación cifrada y datos de cada empresa aislados.
• Sin anuncios. Tus datos no se venden ni se usan para publicidad.
• Tema claro, oscuro o automático, y ayudas en cada pantalla.

Importante: necesitas una cuenta entregada por una empresa cliente de FleetFlow AI. Si tu empresa quiere usar FleetFlow AI, escríbenos a admin@nautilustech.app.
```

## Gráficos (carpeta `docs/google-play/graficos/`)

| Recurso | Archivo | Requisito de Google |
|---|---|---|
| Ícono | `icono-512.png` | PNG 512 x 512, máx. 1 MB |
| Gráfico de funciones | `grafico-destacado.png` | 1024 x 500, JPG o PNG sin transparencia |
| Capturas de teléfono | `captura-01` a `captura-06` | 2 a 8; 1080 x 1920 (9:16) |

Las capturas son de la app real con datos ficticios (Colegio Ficticio de Envigado, placas ABC123, etc.). Se
regeneran con `backend\.venv\Scripts\python docs\herramientas\generar_play_store.py`. No hace falta subir capturas
de tableta mientras la app no se ofrezca para tabletas.
