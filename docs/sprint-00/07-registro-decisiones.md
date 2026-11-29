# Registro de decisiones

Formato: fecha, decisión, alternativas consideradas, consecuencias, responsable.

| Fecha | Decisión | Alternativas | Consecuencias | Aprobó |
|---|---|---|---|---|
| 2026-11-29 | Django 5.2 LTS (ADR-002) | Django 6.0 o 6.1 | Compatible con Jazzmin, DRF, simplejwt y pytest-django; soporte de seguridad hasta abril de 2028 | Juan |
| 2026-11-29 | Ocupan licencia los vehículos ACTIVO y TALLER; INACTIVO o eliminado libera el cupo (ADR-014) | Que todo vehículo no eliminado ocupe cupo | Reactivar un vehículo exige cupo; se audita cada cambio de estado | Juan |
| 2026-11-29 | Reducir el límite por debajo del uso no toca vehículos; solo bloquea altas y reactivaciones (ADR-014) | Obligar a inactivar antes de reducir | Aviso permanente al Dueño hasta volver al límite | Juan |
| 2026-11-29 | Suspensión con eventos `held` guardados en el servidor (ADR-016) | Dejar los pendientes solo en los teléfonos | No hay pérdida de datos aunque un teléfono falle; la reactivación aplica los retenidos | Juan |
| 2026-11-29 | Reparto de módulos por plan de `01-producto.md` (ADR-015) | — | Inspecciones en Esencial; GPS, geocercas, mantenimiento y enlace pasajero en Profesional; voz, OCR y asistente en Inteligente. Los precios siguen siendo propuesta | Juan |
| 2026-11-29 | El Superadministrador no ve datos operativos salvo acceso de soporte concedido por el Dueño (ADR-013) | Acceso total desde la consola | La consola solo registra modelos de plataforma y una vista agregada | Juan |
| 2026-11-29 | `git init` local, sin remoto | — | Repositorio local; push solo con autorización | Juan |
| 2026-11-29 | Sistema visual v1.0 (`propuestas-diseno/`: logo, tokens.css, tokens.json) | Paleta original de `04-diseno.md` | Los tokens reemplazan los hex del documento 04 | Juan |
| 2026-11-29 | Arranque del Sprint 01 según el backlog de `05-plan-sprint-00.md` | — | Se aceptan como baseline los ADR 001–007, 010 y 012, el modelo de datos, la matriz RBAC y los contratos | Juan |
| 2026-11-29 | Mapas: Google Maps Platform (JS API web, SDK Android/iOS con react-native-maps), GPS propio, Routes/Places/Geocoding solo bajo demanda, capa de abstracción hacia MapLibre/OSM (ADR-018) | MapLibre con tiles comerciales o propios | Costo por carga de mapa web; SDK móvil sin costo; sin facturación activa hasta autorización | Juan |
| 2026-11-29 | Mercado inicial: Colombia (Medellín y Valle de Aburrá), es-CO, COP, America/Bogota | — | Precios y textos en COP y español de Colombia | Juan |
| 2026-11-29 | iOS: compilar más adelante en la Mac de Juan; no usar EAS Build (servicio de pago) | EAS Build | Sin costo; builds iOS fuera del alcance hasta nuevo aviso | Juan |
| 2026-11-29 | Arranque del Sprint 03 (vehículos, servicios, asignación, inspección) con los estados propuestos para paradas y viajes | — | Implementados según `01-modelo-datos.md` | Juan |
| 2026-11-29 | Stack obligatorio y restricciones de CLAUDE.md (ADR-017) | — | Tabla de stack en `02-arquitectura.md`; versiones en `08-versiones.md` | Juan (CLAUDE.md) |

## Pendientes

| Decisión | Propuesta | Bloquea |
|---|---|---|
| Facturación sobre licencias contratadas, no sobre vehículos en uso | Sí | Sprint 10 |
| Roles múltiples por membresía | Sí (ya modelado con `MembershipRole`) | Sprint 01: se implementa así salvo que Juan indique lo contrario |
| Sesión Django en la web y tokens en el móvil (ADR-005) | Sí | Sprint 01: se implementa así salvo indicación contraria |
| Estados de paradas, viajes, anticipos y liquidaciones | Los de `01-modelo-datos.md` | Sprints 03 y 04 |
| Activar la facturación de Google Maps Platform y crear claves | Solo con autorización | Sprint 06 |
| IA (ADR-009) y revisión jurídica (ADR-011), incluidos los términos de Google para seguimiento de flota | Cotizar; priorizar código abierto | Sprints 06, 07 y piloto |
| Servicios de pago (Apple Developer, hosting, tiles) | No contratar sin autorización; iOS se compilará en la Mac de Juan | Publicación en App Store y piloto |
