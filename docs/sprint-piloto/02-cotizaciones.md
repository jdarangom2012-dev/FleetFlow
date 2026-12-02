# Cotizaciones para el piloto (sin contratar)

Consultadas el 2026-12-01 en fuentes públicas. Nada se contrata sin autorización expresa de NautilusTech.
Los precios cambian; confirmarlos en la página oficial del proveedor el día de la compra.
Conversión de referencia: 1 USD ≈ 4.000 COP y 1 EUR ≈ 4.500 COP (ajustar a la tasa del día).

## Resumen recomendado para el piloto

| Concepto | Opción recomendada | Costo aproximado |
|---|---|---|
| Servidor | DigitalOcean Basic 2 vCPU, 4 GB, 80 GB (región Nueva York o Atlanta) | USD 24/mes ≈ 96.000 COP/mes |
| Dominio | `.com.co` (o `.co`) | USD 15,5 a 17,7/año ≈ 62.000 a 71.000 COP/año |
| Certificado HTTPS | Let's Encrypt | Gratis |
| Correo saliente | Brevo plan gratuito (300 correos al día) | Gratis |
| Monitoreo de caída | UptimeRobot plan gratuito | Gratis |
| Copia fuera del servidor | Backblaze B2 (los primeros 10 GB son gratis) | Gratis en el piloto; USD 6,95/TB/mes después |
| Mapa | OpenFreeMap (confirmar términos de uso comercial) | Gratis |
| **Total del piloto** | | **≈ 96.000 COP/mes + dominio** |

Con el piloto de 3 a 5 vehículos, el costo de infraestructura queda por debajo del ingreso de 4 vehículos en Plan
Profesional (4 × 30.000 COP = 120.000 COP), cuando el piloto pase a cobro.

## Servidor

| Proveedor | Plan | Precio | Ventajas | Cuidados |
|---|---|---|---|---|
| DigitalOcean | Basic 2 vCPU, 4 GB RAM, 80 GB SSD, 4 TB de tráfico | USD 24/mes | Regiones en EE. UU. (menor latencia desde Colombia), facturación por segundo desde 2026 | 4 GB alcanza para el piloto sin voz ni facturas por IA |
| Hetzner | CX33: 4 vCPU, 8 GB RAM | ≈ EUR 8,49/mes + EUR 0,50 IPv4 | Muy barato y con 8 GB (alcanza para los motores de IA) | Centros de datos en Europa: más latencia; Hetzner subió precios dos veces en 2026; los planes en EE. UU. cuestan más |

Recomendación: DigitalOcean para el piloto por cercanía. Si una empresa del Plan Inteligente AI entra al piloto,
subir a 8 GB o evaluar Hetzner.

Protección de datos (Ley 1581 de 2012): el servidor fuera de Colombia implica transferencia internacional de datos
personales (ubicación de conductores). Incluirlo en la autorización de tratamiento que firma la empresa piloto.

## Dominio

| Registrador | `.com.co` | `.co` |
|---|---|---|
| Spaceship | USD 15,53/año (registro y renovación) | — |
| Dynadot | USD 17,70/año | USD 15,50 registro, USD 31,20 renovación |
| GoDaddy | 58.999 COP el primer año | desde USD 1 el primer año (renovación mayor) |

Revisar siempre el precio de renovación, no solo el del primer año.

## Correo saliente (contraseñas, invitaciones y alertas)

| Opción | Precio | Notas |
|---|---|---|
| Brevo gratuito | 0 | 300 correos al día, un usuario, incluye la marca "Sent with Brevo" |
| Amazon SES | USD 0,10 por cada 1.000 correos | Requiere cuenta de AWS y salir del modo de prueba |

Ambas funcionan por SMTP con la configuración ya preparada (`EMAIL_HOST`, `EMAIL_PORT`, usuario y clave).
Para el piloto basta Brevo gratuito.

## Monitoreo y copias fuera del servidor

- UptimeRobot gratuito: revisa `https://<dominio>/health/ready` cada 5 minutos y avisa por correo. Confirmar los
  límites vigentes del plan gratuito.
- Backblaze B2: USD 6,95/TB/mes, los primeros 10 GB gratis. La copia diaria del piloto pesa pocos megabytes.

## Mapa

Las teselas públicas de OpenStreetMap no admiten uso comercial intensivo (aviso `fleetflow.W001`).

| Opción | Precio | Notas |
|---|---|---|
| OpenFreeMap | Gratis, sin límites publicados | Compatible con MapLibre; confirmar términos para uso comercial |
| MapTiler | Gratis solo para uso no comercial; plan Flex USD 30/mes | El plan gratuito se detiene al llegar al límite |
| Teselas propias | Costo del disco del servidor | Más trabajo de mantenimiento; opción para después del piloto |

## Fuentes

- [Hetzner: aumentos de precio de 2026](https://northflank.com/blog/hetzner-cloud-server-price-increases) y [AgentDeals: precios Hetzner 2026](https://agentdeals.dev/hetzner-pricing-2026)
- [DigitalOcean: precios de Droplets](https://digitalocean.com/pricing/droplets) y [documentación de precios](https://docs.digitalocean.com/products/droplets/details/pricing/)
- [Spaceship .com.co](https://www.spaceship.com/zh-HK/domains/cctld/com-co/), [Dynadot .com.co](https://www.dynadot.com/es/dominio/com.co), [Dynadot .co](https://www.dynadot.com/es/dominio/co), [GoDaddy Colombia](https://www.godaddy.com/resources/latam/stories/descubre-el-mejor-sitio-de-dominios-de-colombia)
- [Amazon SES: precios](https://aws.amazon.com/ses/pricing/) y [Brevo: límites del plan gratuito](https://help.brevo.com/hc/en-us/articles/208580669)
- [Backblaze B2: precios](https://www.backblaze.com/cloud-storage/pricing)
- [OpenFreeMap](https://openfreemap.org) y [MapTiler: planes](https://www.maptiler.com/cloud/plans)
