# Personas sin correo: crear conductores y enviarles el acceso por WhatsApp

Fecha: 2026-12-04 · Pedido de Juan en el piloto · Decisión técnica: ADR-030.

## Qué cambia

| Antes | Ahora |
|---|---|
| Usuarios solo permitía **invitar por correo** (enlace de 72 h). | **Crear persona** es lo principal: nombre, roles, celular; usuario, correo y documento opcionales. |
| El conductor necesitaba correo. | El correo es opcional. Entra con su **usuario** (por ejemplo `carlos.rios`). |
| En el piloto el correo no salía (modo consola). | El sistema genera una **contraseña temporal corta** (por ejemplo `Ruta4827`, distinta para cada persona) y la muestra **una vez** con **Enviar por WhatsApp** y **Copiar mensaje**. |
| Con contraseña temporal, la app decía "cámbiala en el panel web". | La app muestra **Crea tu contraseña** y entra directo. |
| Si olvidaba la contraseña, dependía del correo. | El administrador pulsa **Nueva contraseña temporal** y se la envía otra vez por WhatsApp. |
| — | La invitación por correo sigue como **opción secundaria** ("O invitar por correo"). |

## Criterios de aceptación (pruebas en `backend/tests/test_personas_sin_correo.py`)

1. El Dueño o Administrador crea un conductor con nombre y celular, sin correo; ve usuario y contraseña temporal una sola vez y un enlace de WhatsApp con el mensaje listo.
2. El conductor queda en Conductores vinculado a su cuenta, o se vincula al que ya existía sin duplicarlo.
3. Con la contraseña temporal, la app pide crear la propia y deja entrar; la temporal y el permiso de cambio dejan de servir.
4. La empresa no crea Dueños ni Administradores, ni repite usuario o correo de la plataforma. Un Despachador no puede crear personas; con suscripción suspendida tampoco se puede.
5. "Nueva contraseña temporal" funciona sin correo, cierra la sesión del celular y no aplica a Dueños, Administradores, a uno mismo ni a quien también trabaja en otra empresa.
6. Una empresa no ve ni restablece personas de otra. Todo queda en la auditoría.
7. Invitar por correo sigue funcionando.

Resultados: backend **724 pruebas pasan** (25 nuevas). App: **106 pruebas pasan** (1 nueva) y `tsc` sin errores.

## Configuración opcional

`FF_APP_DOWNLOAD_URL` en `.env.prod`: enlace privado para descargar el APK (por ejemplo, un enlace de Google Drive
compartido solo con quien lo tenga). Si está vacío, el mensaje dice que el instalador se envía aparte.

## Qué necesita la app

El cambio de contraseña dentro de la app requiere **un APK nuevo** (los conductores que ya tienen la app de prueba
deben actualizarla). Mientras tanto, con el APK anterior, el conductor puede crear su contraseña desde el navegador
del celular en `https://<servidor>/app/` y luego entrar a la app.
