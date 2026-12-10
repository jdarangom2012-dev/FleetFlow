# Contenido de la app: seguridad de datos, permisos y cuestionarios

Respuestas para Play Console > **Supervisar y mejorar > Política > Contenido de la app**. Están basadas en lo que
hace el código hoy (app móvil Expo SDK 58, `mobile/`). Si la app cambia, revisar esta hoja antes de cada versión.

## 1. Política de privacidad
`https://fleetflow.52-165-89-25.nip.io/privacidad/`

## 2. Acceso a la app
"Todas o algunas funciones están restringidas" → agregar instrucciones:
- Usuario y contraseña de un **conductor de la empresa de demostración** en el servidor del piloto (datos ficticios,
  sin verificación en dos pasos). Juan la crea en la consola; la contraseña la escribe Juan directamente en Play
  Console, no va en este repositorio.
- Instrucción: "Inicie sesión con el usuario indicado. En Servicios abra el servicio asignado y oprima En camino; acepte
  el aviso de ubicación. En Gastos > Por voz puede dictar un gasto."
- Mantener ese servicio asignado y la cuenta activa mientras Google revisa.

## 3. Anuncios
No, la app no contiene anuncios.

## 4. Clasificación del contenido (cuestionario IARC)
Categoría: **Todas las demás tipos de apps** (utilidad, productividad). Respuestas: No a violencia, sexo, lenguaje,
drogas, apuestas y compras digitales. Interacción de usuarios: **No** chat ni contenido entre usuarios. **Comparte la
ubicación del usuario con otros: Sí** (la empresa ve el recorrido del conductor durante el servicio). Resultado
esperado: apto para todos con el elemento interactivo "Comparte la ubicación".

## 5. Público objetivo
Solo **18 años o más**. No atrae a niños.

## 6. Otras declaraciones
| Pregunta | Respuesta |
|---|---|
| App de noticias | No |
| App gubernamental | No |
| Funciones financieras | "Mi app no ofrece funciones financieras" (registra gastos operativos, no presta ni mueve dinero) |
| App de salud | No |
| ID de publicidad | No usa el ID de publicidad (verificar en el manifiesto del AAB que no aparezca `AD_ID`) |
| Apps de VPN, accesibilidad, gestión de archivos | No |

## 7. Seguridad de los datos

Preguntas generales:
- ¿Recopila o comparte datos de usuario? **Sí**.
- ¿Todos los datos se cifran en tránsito? **Sí** (solo HTTPS; la compilación de producción rechaza `http://`).
- Creación de cuentas: **Usuario y contraseña** (las crea la empresa, no hay registro público).
- URL para solicitar eliminación de cuenta: `https://fleetflow.52-165-89-25.nip.io/eliminar-cuenta/`
- ¿Se puede pedir que se borren datos sin borrar la cuenta? **Sí** (mismo canal).

"Compartir" en el formulario de Google significa enviar datos a terceros. La empresa cliente es la responsable de los
datos y NautilusTech el encargado, y Azure es proveedor de servicio: por eso se marca **No compartido** en todo.

| Tipo de dato (categoría de Google) | Recopilado | Opcional | Finalidades |
|---|---|---|---|
| Ubicación > Ubicación precisa | Sí | Sí (el conductor puede negar el permiso) | Funcionalidad de la app |
| Información personal > Nombre | Sí | No | Funcionalidad de la app, Administración de la cuenta |
| Información personal > Dirección de correo | Sí | Sí (la cuenta puede no tener correo) | Administración de la cuenta |
| Información personal > ID de usuario | Sí | No | Administración de la cuenta, Seguridad y prevención de fraudes |
| Información financiera > Otra información financiera (gastos registrados) | Sí | No | Funcionalidad de la app |
| Fotos y videos > Fotos | Sí | Sí | Funcionalidad de la app |
| Audio > Grabaciones de voz o sonido | Sí | Sí | Funcionalidad de la app |
| Actividad en la app > Otro contenido generado por el usuario (novedades, inspecciones) | Sí | No | Funcionalidad de la app |
| ID del dispositivo u otros IDs (identificador de la instalación) | Sí | No | Funcionalidad de la app, Seguridad y prevención de fraudes |

No se recopilan: contactos, mensajes, calendario, historial web, archivos, salud, información de apps instaladas,
registros de fallas ni diagnósticos (no hay servicio externo de reporte de errores).

Ninguno de estos datos se procesa de forma "efímera" salvo el audio, que se borra a los 7 días; marcar "No" en
efímero para todos (opción conservadora).

## 8. Permisos y servicio en primer plano

La app usa la ubicación **solo con el permiso "mientras se usa la app"** y un servicio en primer plano de tipo
`location` con notificación visible, que el conductor inicia al empezar un servicio. **No** pide
`ACCESS_BACKGROUND_LOCATION`, así que no hace falta el formulario de ubicación en segundo plano.

Sí hace falta la declaración de **servicio en primer plano** (Contenido de la app > Permisos de servicio en primer
plano):
- Tipo: **Ubicación**. Caso de uso: **Seguimiento de recorrido / navegación** (similar a "seguimiento de viajes").
- Descripción: "Durante un servicio de transporte asignado, la app registra la ubicación del vehículo para que la
  empresa vea el recorrido en tiempo real y reciba alertas de velocidad. El conductor lo inicia al marcar 'En camino',
  ve una notificación permanente y el servicio se detiene solo al finalizar el servicio."
- Impacto si se interrumpe: "La empresa pierde el recorrido del vehículo y las alertas de velocidad del servicio en curso."
- **Video** (enlace de YouTube no listado, 30 a 60 segundos, grabado en el A54 con la cuenta de demostración):
  1. Abrir la app e iniciar sesión.
  2. Abrir un servicio y oprimir "En camino".
  3. Mostrar el aviso de ubicación y oprimir "Aceptar y activar"; conceder "Mientras se usa la app".
  4. Bajar la cortina y mostrar la notificación "FleetFlow: ubicación activa".
  5. Apagar la pantalla unos segundos y volver.
  6. Finalizar el servicio y mostrar que la notificación desaparece.

Permisos que quedan en la app después del ajuste propuesto: ubicación precisa y aproximada, servicio en primer plano
de ubicación, cámara (al tomar foto), micrófono (al grabar), notificaciones, internet, estado de red, biometría del almacén seguro y vibración (verificado en el manifiesto del AAB 1.0.0 (1); sin `AD_ID`). Se bloquean los que
no se usan: `SYSTEM_ALERT_WINDOW`, `READ_EXTERNAL_STORAGE`, `WRITE_EXTERNAL_STORAGE`.
