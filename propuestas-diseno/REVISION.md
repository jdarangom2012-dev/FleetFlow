# Revisión de diseño · FleetFlow AI (v1.0 · APROBADA)

> **Estado: aprobada por Juan el 29-nov-2026 como sistema visual definitivo.** Desde ahora `paleta/tokens.css` y `paleta/tokens.json` son la fuente oficial de colores para el panel web (Tailwind) y la app (Expo), y reemplazan la paleta escrita en `docs/04-diseno.md`. El logo oficial es el de `logo/`. `pantallas/manual-propuesta.html` es la referencia visual para el sprint de interfaz.

Fecha: 29-nov-2026. Nada de lo original se modificó: todo lo nuevo está en `propuestas-diseno/`.
Para ver las pantallas abre `pantallas/manual-propuesta.html` en el navegador y prueba los botones Claro / Oscuro / Automático y los "?".

## 1. Logo

**Cómo estaba:** no existe un archivo de logo. En el manual la marca es el carácter "◉" + el texto "FleetFlow AI" en menta. El doc 04 describe la idea ("ruta curva con dos puntos y silueta F") pero nunca se dibujó.

**Opinión:** la idea del doc es buena (dice flota + recorrido + F), pero un símbolo de texto no sirve como ícono de app, favicon ni para la tienda.

**Propuesta (`logo/`):** dibujé ese concepto. La F es una ruta: nace en un punto de origen (anillo), sube con una curva y termina en un punto de destino. El brazo medio completa la F.
- `fleetflow-icono.svg`: ícono de app/favicon (fondo navy). Se lee bien a 16 px.
- `fleetflow-horizontal-claro.svg` / `-oscuro.svg`: logotipo con "Fleet" fuerte, "Flow" ligero y "AI" en el color de acción.
- `fleetflow-simbolo-sin-fondo.svg` y `fleetflow-monocromo.svg` (usa `currentColor`, para sellos, PDF, facturas).

Pendiente antes de usarlo comercialmente: convertir textos a contornos con la fuente final (Poppins) y validar marca/dominio, como ya dice el doc 04.

## 2. Colores

**Opinión:** la paleta actual es buena y la mantuve. Medí contraste WCAG y los textos pasan AA (texto 13,6:1; muted 5,6:1; blanco sobre teal 5,0:1; menta sobre navy 8,2:1). Problemas encontrados:

| Problema | Por qué importa | Solución |
|---|---|---|
| Borde #DCE4EA (1,3:1) es el único borde | Los campos de formulario no se distinguen del fondo (WCAG pide 3:1 para bordes de controles) | Nuevo `border-control` #7A8D9C (3,4:1). #DCE4EA queda solo para separadores |
| El tema oscuro solo define fondo, superficie y texto | Teal #087F5B sobre oscuro casi no se ve; errores/avisos sin color definido | Tema oscuro completo: primario = menta con texto #0B2230 (9,2:1), muted #A9BBC8, estados propios |
| Menta #40D9B1 sobre fondo claro = 1,7:1 | Si alguien lo usa en tema claro, ilegible | Regla escrita: menta solo sobre fondos oscuros |
| Sin color de éxito, ni de foco, ni hover | Cada pantalla los inventaría | `success`, `focus` (#175CD3 / #84ADFF), `primary-hover` y tintes de fondo para cada estado |

Archivos: `paleta/tokens.css` (variables listas para Tailwind/CSS con claro, oscuro y automático) y `paleta/tokens.json` (para React Native). Todos los pares verificados ≥4,5:1 en texto y ≥3:1 en bordes/foco.

## 3. Pantallas

**Cómo estaban (`docs/manual.html`):** 14 tarjetas iguales, todas oscuras, cada una una lista de filas. Datos, botones y estados se ven idénticos (p. ej. "Guardar" se ve igual que "$120.000"), el "?" de cada fila repite la misma frase de la pantalla, no existe tema claro, el dashboard y el mapa web se muestran como teléfono, y no se ven la barra de sincronización, el botón de voz destacado ni las pestañas que pide el doc 04.

**Propuesta (`pantallas/manual-propuesta.html`):** 7 pantallas del conductor + dashboard web, con datos ficticios:
- **Una acción principal por pantalla**, abajo y al alcance del pulgar, 48 px mínimo.
- **Campos reales con etiqueta visible**; el valor del gasto es lo más grande.
- **Ayudas "?" específicas** tomadas del catálogo del doc 04 (galones, odómetro, sincronizar, margen, empresa), abiertas como hoja inferior (funciona sin hover, se cierra con Escape).
- **Estados con icono + palabra**, nunca solo color (Seguro/Revisar/Falta, Bien/Falla, Vencido/15 días).
- **Barra de sincronización persistente** y botón de voz central en la barra de pestañas.
- **Voz/OCR muestra la certeza de cada dato** para corregir solo lo dudoso.
- **Servicio como línea de tiempo** con solo el siguiente paso válido (inspección → salida → recogida → cierre).
- **Sin conexión con mensaje que calma** ("tus datos están a salvo") y lista de pendientes.
- **Dashboard web real:** sidebar agrupado (Operación / Finanzas / Cuenta en vez de 18 opciones planas), KPIs con comparación, margen con "cobertura de datos" (regla del PRD) y lista "Requiere atención".
- **Temas claro, oscuro y automático** con selector y preferencia guardada.

## 4. Siguientes pasos sugeridos
1. Mover `tokens.css` al tema de Tailwind y `tokens.json` al tema de Expo en el sprint de UI (no toqué código).
2. Reemplazar `docs/manual.html` por esta versión cuando haya capturas reales.
3. Probar el login, gasto y voz con 2–3 conductores reales del piloto.
