# Base de los conductores (16-dic-2026)

Pedido de un cliente, aprobado por Juan: la **base** es la plata que la empresa le entrega al conductor 3 o 4 veces por semana para peajes y gastos del camino. Se necesita ver cada entrega con su día y lo que va sumando cada conductor.

## Decisión

- La base **es el anticipo** que ya existía (`expenses.Advance`, Sprint 04). No se creó otro modelo: así la base se cruza con los gastos y entra en la liquidación sin duplicar reglas. En la interfaz se llama «Base».
- Módulo: `SETTLEMENTS` (Profesional e Inteligente AI), igual que antes. Si NautilusTech decide abrirla a Esencial, es un cambio del documento 06 y de la configuración del módulo.
- Permisos: registrar y anular base, Dueño, **Administrador** (nuevo) y Financiero. Ver, además el Auditor. El conductor ve su base y su saldo en la app.

## Panel web: `/app/base/` (antes `/app/anticipos/`, que sigue funcionando)

- Tabla semanal (lunes a domingo, hora de Colombia) con una fila por conductor y una columna por día: cada celda suma la base entregada ese día.
- Columnas: base de la semana y número de entregas, gastos aprobados de la semana (pendientes entre paréntesis), **base sin liquidar**, **gastado** (aprobados sin liquidar) y **le queda** (base sin liquidar − gastado; en rojo si es negativo, es decir, la empresa le debe al conductor).
- «Dar base hoy»: registro rápido en la misma fila, con el último valor entregado a ese conductor ya propuesto.
- Formulario «Registrar base» con día de entrega (hoy por defecto; no se aceptan fechas futuras ni de más de 62 días).
- Navegación por semanas y lista de entregas de la semana, filtrable por conductor, con anulación con motivo.
- Auditoría: «Base entregada al conductor» y «Base anulada».

## App del conductor

- La tarjeta de Gastos dice «Te queda de la base» y «Base recibida».
- Corrección: los gastos que ya entraron en una liquidación cerrada ya no se restan del saldo en el teléfono. El servidor envía `settled` en cada gasto y, al cerrar una liquidación, avisa al teléfono de esos gastos. Este cambio llega con la próxima versión de la app en Google Play.

## Pruebas

- `backend/tests/test_base_conductores.py`: suma por día y semana, saldo, fechas inválidas, semana anterior, anulación, liquidación cerrada, roles y aislamiento entre empresas.
- `mobile/src/features/expenses/expenses.test.ts`: lo liquidado no se resta del saldo.
