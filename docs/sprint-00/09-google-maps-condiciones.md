# Google Maps Platform: condiciones comerciales, licencias, costos y restricciones

Fecha: 2026-11-29 · Contexto: ADR-018 · Estado: **validación documental**. No se creó ninguna cuenta ni clave y no se activó la facturación.

> Los valores vienen de la documentación pública de Google y de fuentes secundarias consultadas el 2026-11-29. Google cambia sus precios y términos con frecuencia. Antes de activar la facturación hay que confirmar cada cifra en la lista oficial de precios y en la calculadora de Google Cloud con la cuenta de NautilusTech. Las cifras marcadas como "fuente secundaria" no se verificaron contra la página oficial.

## 1. Modelo de cobro vigente

- Desde el 1 de marzo de 2025 ya no existe el crédito mensual de 200 USD. Cada SKU tiene un **umbral gratuito mensual propio** según su categoría: **Essentials 10.000**, **Pro 5.000** y **Enterprise 1.000** eventos al mes (página oficial de categorías de precios).
- Superado el umbral, se cobra por cada 1.000 eventos, con descuentos por volumen.
- **No hay un tope de gasto automático.** El gasto se controla con cuotas diarias por API y con alertas de presupuesto en Google Cloud.
- Hace falta una cuenta de facturación con tarjeta. Es un servicio de pago, así que **requiere la autorización de Juan** (CLAUDE.md, restricción 8).

## 2. SKUs que usaría FleetFlow

| Uso en FleetFlow | SKU | Categoría | Gratis/mes | Precio tras el umbral |
|---|---|---|---|---|
| Mapa en la app (Android/iOS) | Mobile Native Dynamic Maps | — | Sin límite | **0 USD** (documentación oficial del SDK) |
| Mapa en el panel web | Dynamic Maps (Maps JavaScript API) | Essentials | 10.000 cargas | ~7 USD por 1.000 cargas (fuente secundaria) |
| Dirección → coordenadas al crear paradas | Geocoding | Essentials | 10.000 | ~5 USD por 1.000 (fuente secundaria) |
| Autocompletado de direcciones | Places Autocomplete | Por verificar (depende de la sesión y de los campos pedidos) | Por verificar | Por verificar |
| "Calcular ruta" bajo demanda | Routes: Compute Routes | Essentials o Pro, según los campos pedidos | 10.000 o 5.000 | Por verificar |
| Posiciones GPS en tiempo real | **Ninguno**: GPS propio, PostGIS y WebSocket | — | — | 0 USD |

Para que Routes y Places se cobren como Essentials y no como Pro o Enterprise, se pedirán solo los campos mínimos (*field masks*).

## 3. Estimación de costo mensual (escenarios)

Supuestos:
- Una carga de mapa web por visita a la pantalla de Mapa o Historial, sin recargar por cada actualización de posición.
- 22 días hábiles al mes.
- Geocoding solo al crear paradas nuevas.

| Escenario | Cargas de mapa web/mes | Geocoding/mes | Costo estimado |
|---|---|---|---|
| Piloto: 10 empresas, 3 usuarios web, 15 visitas/día | 9.900 | ~6.000 | **0 USD** (dentro del umbral gratuito) |
| 50 empresas, mismo uso | 49.500 | ~30.000 | ~277 USD de mapas + ~100 USD de geocoding ≈ **380 USD** |
| 200 empresas | 198.000 | ~120.000 | ~1.316 USD de mapas + ~550 USD de geocoding ≈ **1.870 USD** antes de descuentos por volumen |

Lectura: con 50 empresas de 25 vehículos (1.250 licencias) en el plan Profesional (10.000 COP), el ingreso es de unos 12,5 millones de COP al mes (≈ 3.100 USD a 4.000 COP/USD, tasa supuesta). Google representaría alrededor del 12 % de ese ingreso. Para reducirlo: guardar en caché las coordenadas de direcciones repetidas dentro del límite de 30 días, limitar el autocompletado y evitar recargas del mapa. El SDK móvil no tiene costo.

## 4. Restricciones de licencia relevantes

1. **Caché**: las coordenadas obtenidas de Geocoding, Routes, Places y otras APIs solo se pueden guardar **hasta 30 días consecutivos**. El `place_id` tiene un régimen distinto (fuente secundaria: se puede guardar sin límite).
   → FleetFlow guarda como dato propio las coordenadas que el usuario confirma sobre el mapa o que vienen del GPS propio. Lo que devuelve Google se trata como caché que vence.
2. **Contenido de Google con mapas ajenos**: los términos (texto verificado en la versión EEA) prohíben usar contenido de Geocoding con un mapa que no sea de Google, salvo latitud, longitud y `place_id`.
   → La migración a MapLibre/OSM solo puede llevar coordenadas, nunca direcciones formateadas ni geometrías de rutas de Google.
3. **Navegación**: está restringida la navegación paso a paso y la guía de ruta en tiempo real con los SDK de mapas; para eso Google ofrece el Navigation SDK, con otra licencia.
   → FleetFlow no ofrece navegación; el conductor usa su app de navegación de preferencia.
4. **Seguimiento de flota comercial**: versiones antiguas de los términos exigían un SKU específico para *asset tracking*. La FAQ actual de Google dice que no hay restricción para mostrar datos en tiempo real si se cumplen los términos.
   → **Riesgo abierto**: confirmarlo con Google o con revisión jurídica antes del piloto pago.
5. **Atribución y marca**: se deben mostrar el logo y los avisos de Google sobre el mapa, sin ocultarlos.
6. **Offline**: los términos no permiten descargar mosaicos para uso sin conexión.
   → La app no promete mapa offline.

## 5. Controles obligatorios al activar (Sprint 06)

- **Proyectos y claves**:
  - Un proyecto de Google Cloud por ambiente (desarrollo, pruebas, producción).
  - Claves separadas por plataforma y restringidas:
    - web: *referrer* HTTP y solo Maps JavaScript API;
    - Android: paquete + SHA-1;
    - iOS: bundle ID;
    - backend: IP del servidor y solo Geocoding, Routes y Places.
- **Límites de gasto**:
  - Cuotas diarias por API, con margen sobre el escenario esperado.
  - Alertas de presupuesto al 50, 90 y 100 % de un tope mensual que Juan aprobará.
- **Medición propia**: el backend registra un contador por servicio y por empresa (tabla `MapsUsage`) y alerta por consumo anómalo.
- **Gestión de claves**: en variables de entorno, nunca en Git; rotación documentada.

## 6. Fuentes

- [Pricing categories — Google for Developers](https://developers.google.com/maps/billing-and-pricing/pricing-categories)
- [Maps SDK for Android — Usage and Billing](https://developers.google.com/maps/documentation/android-sdk/usage-and-billing)
- [Maps SDK for iOS — Usage and Billing](https://developers.google.com/maps/documentation/ios-sdk/usage-and-billing)
- [Google Maps Platform Service Specific Terms](https://cloud.google.com/maps-platform/terms/maps-service-terms)
- [Google Maps Platform EEA Service Specific Terms](https://cloud.google.com/terms/maps-platform/eea/maps-service-terms)
- [Google Maps Platform Terms of Service](https://cloud.google.com/maps-platform/terms)
- [Google Maps Platform FAQ](https://developers.google.com/maps/faq)
- [Expo — react-native-maps (SDK 58)](https://docs.expo.dev/versions/v58.0.0/sdk/map-view/)
- Fuentes secundarias de precios: [StoreRocket](https://storerocket.io/learn/google-maps-api-pricing), [Woosmap](https://www.woosmap.com/blog/google-maps-api-pricing-breakdown), [Geoapify](https://www.geoapify.com/is-google-maps-api-free/)
