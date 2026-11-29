"""Genera docs/manual.html (manual ilustrado). Datos ficticios.

Uso: py -3.12 docs/herramientas/generar_manual.py docs/manual.html
Las capturas reales salen de las pruebas E2E (e2e/) en docs/sprint-XX/evidencias/.
"""
import html, sys

OUT = sys.argv[1]
esc = html.escape

# Cada pantalla: (id, titulo, descripcion, plan_badge|None, items)
# item: (etiqueta, ayuda, tipo)  tipo: item|btn|warn|ok|field|ro|danger
MOBILE = [
 ("m-login","Login","Acceso con cuenta existente. No hay registro público: las cuentas se crean por invitación.",None,[
  ("Correo","Correo con el que fuiste invitado. Ejemplo: conductor@empresa-ejemplo.co","field"),
  ("Contraseña","Mínimo 12 caracteres. Usa el ojo para mostrarla u ocultarla. Los errores no dicen si el correo existe.","field"),
  ("Ingresar","Valida tus datos en línea. Sin conexión solo entra una sesión ya autenticada en las últimas 72 h (propuesta).","btn"),
  ("Recuperar contraseña","Envía un enlace temporal a tu correo si la cuenta existe.","item"),
  ("¿No tienes cuenta? Pide invitación","FleetFlow no permite crear cuentas ni empresas por cuenta propia. Tu empresa o NautilusTech te envían una invitación.","item")]),
 ("m-empresa","Selector de empresa","Si perteneces a varias empresas, eliges una. Los datos de cada empresa quedan separados en el teléfono.",None,[
  ("Transportes Ejemplo S.A.S. · Conductor","Empresa y rol con el que trabajarás. Cambiar de empresa no mezcla datos ni borra pendientes de la otra.","item"),
  ("Rutas Demo Ltda. · Conductor","Segunda empresa ficticia. Sus pendientes se sincronizan solo cuando la seleccionas.","item"),
  ("Continuar","Carga la información de la empresa elegida, su plan y los módulos disponibles.","btn")]),
 ("m-inicio","Inicio conductor","Vehículo, viaje activo y estado de sincronización.",None,[
  ("ABC123 · Viaje activo","Vehículo y servicio asignados hoy. Solo ves lo que el despachador te asignó.","item"),
  ("Registrar gasto","Dinero pagado durante la operación: combustible, peajes, alimentación, etc.","btn"),
  ("Registrar por voz","Dicta el gasto estando detenido; revisas y confirmas antes de guardar. Solo si tu plan incluye Voz.","item"),
  ("Sincronizando 8/12","8 de 12 registros confirmados por el servidor. El avance se basa en confirmaciones reales, no en un temporizador.","ok")]),
 ("m-servicios","Servicios","Selecciona un servicio asignado y registra cada transición estando detenido.",None,[
  ("Medellín → Aeropuerto","Servicio asignado con horario, paradas y cantidad de pasajeros.","item"),
  ("Iniciar servicio","Registra la salida y activa la ubicación autorizada (si el plan incluye GPS). Requiere inspección sin fallas críticas.","btn"),
  ("Registrar recogida","Marca la parada como atendida. Con varias paradas, cada una se marca por separado.","item"),
  ("Finalizar servicio","Pide odómetro final, que debe ser mayor o igual al inicial.","item")]),
 ("m-gastos","Gastos","Registra importe y categoría; adjunta evidencia y confirma.",None,[
  ("Combustible","Categoría del gasto. Combustible pide además tipo, cantidad y odómetro.","field"),
  ("$120.000","Valor pagado en pesos, sin decimales. Debe ser mayor que cero.","field"),
  ("Odómetro 45.230 km","Lectura del tablero al tanquear. Ayuda a calcular rendimiento.","field"),
  ("Adjuntar factura","Foto del comprobante. Se guarda en el teléfono y se sube cuando hay red.","item"),
  ("Guardar","Queda pendiente de aprobación por el área financiera. Funciona sin conexión.","btn")]),
 ("m-voz","Voz y factura","Graba o fotografía estando detenido. Revisa los datos extraídos antes de confirmar.","Plan Inteligente",[
  ("Grabar audio","Ejemplo: «Peaje Copacabana, quince mil pesos». Sin red, el audio espera en cola.","btn"),
  ("Fotografiar factura","Lectura automática del comprobante (OCR). Puede equivocarse: revisa siempre.","item"),
  ("Monto detectado $120.000","Dato sugerido con su nivel de confianza. Los campos faltantes aparecen vacíos, nunca inventados.","warn"),
  ("Confirmar","Solo al confirmar se crea el gasto.","btn")]),
 ("m-inspeccion","Inspección","Marca cada elemento y reporta fallas antes de salir.",None,[
  ("Llantas ✓","Estado visual y presión. Una falla crítica impide iniciar el servicio hasta que se autorice.","item"),
  ("Luces ✓","Altas, bajas, direccionales y freno.","item"),
  ("Frenos ✓","Respuesta del pedal y freno de mano.","item"),
  ("Reportar hallazgo","Describe la falla y adjunta foto. Se notifica al administrador.","warn")]),
 ("m-sync","Sincronización","Consulta pendientes; reintenta si hay error. No borres datos locales.",None,[
  ("Sin internet · 12 pendientes","Registros guardados en el teléfono que aún no llegan al servidor. No se pierden al cerrar la app.","warn"),
  ("3 retenidos","El servidor los recibió y guardó, pero la suscripción de la empresa está suspendida. Se aplicarán al reactivarla.","warn"),
  ("Último envío 10:35","Hora de la última confirmación del servidor.","item"),
  ("Sincronizar ahora","Envía pendientes y recibe cambios. También ocurre solo al recuperar señal.","btn")]),
]

PANEL = [
 ("p-dashboard","Dashboard","Filtra por periodo y vehículo. Revisa cobertura de costos.",None,[
  ("25 vehículos","Vehículos activos en el periodo filtrado.","item"),
  ("486 servicios","Servicios finalizados en el periodo.","item"),
  ("Ingresos $48.600.000","Ingreso reconocido de servicios finalizados.","item"),
  ("Margen estimado $16.150.000","Ingresos menos costos asignados. Se muestra la cobertura de datos para saber qué tan completo es.","ok")]),
 ("p-mapa","Mapa","Consulta última posición y antigüedad. No confundir última posición con ubicación actual.","Plan Profesional",[
  ("ABC123 · hace 15 s","Última posición recibida y hace cuánto. Reciente: hasta 90 s.","ok"),
  ("DEF456 · sin conexión","Más de 5 min sin datos. Puede ser túnel, batería o falta de señal; no implica falla.","warn"),
  ("Historial de recorrido","Trayecto de un servicio. Retención propuesta: 90 días de detalle.","item")]),
 ("p-vehiculos","Vehículos y licencias","Cada vehículo activo o en taller ocupa una licencia. El límite lo fija NautilusTech.",None,[
  ("Licencias: 18 de 25 en uso","Vehículos que hoy ocupan cupo frente a los contratados. Aviso al llegar al 80 %.","ok"),
  ("Agregar vehículo","Registra un vehículo nuevo si hay cupo. El servidor valida el límite aunque dos personas lo intenten a la vez.","btn"),
  ("Inactivar vehículo","Libera su licencia sin borrar su historial (regla propuesta). Reactivarlo exige cupo.","item"),
  ("Límite alcanzado (25/25)","El botón Agregar se deshabilita. Inactiva un vehículo o solicita más licencias a NautilusTech.","danger")]),
 ("p-suscripcion","Suscripción y licencias","Consulta de solo lectura. Solo NautilusTech puede modificar plan, licencias o vigencia.",None,[
  ("Plan Profesional","Conjunto de módulos contratados. Ver lista de módulos incluidos.","ro"),
  ("Módulos: Núcleo, GPS, Geocercas, Mantenimiento…","Funcionalidades habilitadas por el plan. Lo no incluido no aparece en el menú.","ro"),
  ("Vigencia 01/11/2026 – 31/10/2027","Fechas en que la suscripción es válida.","ro"),
  ("Solicitar cambio","Envía una solicitud a NautilusTech. No cambia nada hasta que el superadministrador la aplique.","btn")]),
 ("p-usuarios","Usuarios e invitaciones","Invita personas y asigna uno o varios roles. No existe registro libre.",None,[
  ("Invitar usuario","Envía un enlace de un solo uso que expira en 72 h (propuesta).","btn"),
  ("Roles: Financiero, Auditor","Un usuario puede tener varios roles; recibe la suma de permisos, pero nunca aprueba sus propios gastos.","field"),
  ("Acceso de soporte","Solo el Dueño concede a NautilusTech lectura temporal. Cada consulta queda auditada.","item")]),
 ("p-liquidacion","Liquidación","Revisa anticipos, gastos aprobados y saldo; cierra con autorización.",None,[
  ("Anticipo $200.000","Dinero entregado al conductor. No es costo.","item"),
  ("Gastos $167.000","Solo gastos aprobados.","item"),
  ("Saldo $33.000","Anticipo menos gastos: el conductor devuelve. Si es negativo, la empresa reembolsa.","ok"),
  ("Aprobar","Cierra la liquidación y bloquea edición. Queda en auditoría.","btn")]),
 ("p-mantenimiento","Mantenimiento y documentos","Registra vencimientos y tareas preventivas.",None,[
  ("SOAT · vence en 15 días","Alertas a 30, 15 y 7 días. FleetFlow no certifica la validez legal del documento.","warn"),
  ("Cambio de aceite","Tarea por fecha o kilometraje. Solo con módulo Mantenimiento (plan Profesional).","item"),
  ("Registrar novedad","Orden de mantenimiento con costo y disponibilidad del vehículo.","btn")]),
 ("p-reportes","Reportes","Exporta los filtros actuales a Excel.",None,[
  ("Periodo noviembre","Rango de fechas del reporte, en hora de Colombia.","field"),
  ("Exportar Excel","Descarga exactamente los filtros actuales; los totales coinciden con el dashboard.","btn")]),
 ("p-suspendida","Empresa suspendida","Vista con suscripción suspendida.",None,[
  ("Suscripción suspendida","Puedes consultar y exportar. Tus datos y pendientes de sincronización se conservan.","danger"),
  ("Exportar Excel","Disponible durante la suspensión según contrato.","btn"),
  ("Registrar servicio (deshabilitado)","Las operaciones nuevas se habilitan cuando NautilusTech reactive la suscripción.","ro")]),
 ("p-ajustes","Ayuda y ajustes","Cambia tema, revisa privacidad y consulta ayudas.",None,[
  ("Tema automático","Claro, oscuro o según el sistema. Se recuerda tu elección.","field"),
  ("Ayuda contextual","Activa o repite el recorrido guiado de tu rol.","item"),
  ("Privacidad","Qué datos se recogen, para qué y cuánto tiempo se guardan.","item"),
  ("Cerrar sesión","Si hay pendientes, se avisa antes y se conservan protegidos.","item")]),
]

# Jazzmin: (id, titulo, descripcion, breadcrumb, kind, content)
JZ = [
 ("j-login","Login de la consola + MFA","Solo personal NautilusTech. Los usuarios de empresa no tienen acceso.","Consola · Login","login",[
  ("Usuario staff","Cuenta interna de NautilusTech. Una cuenta de empresa nunca puede entrar aquí."),
  ("Contraseña","Contraseña de la cuenta staff. 5 intentos fallidos bloquean temporalmente y quedan en auditoría."),
  ("Código MFA (6 dígitos)","Código de la app autenticadora. Obligatorio para todo el personal."),
  ("Entorno: STAGING","Etiqueta visible del entorno para evitar cambios por error en producción.")]),
 ("j-inicio","Inicio de plataforma","Indicadores generales sin datos operativos de las empresas.","Inicio","dashboard",[
  ("Empresas activas: 42","Empresas con suscripción ACTIVA o PRUEBA."),
  ("Suspendidas: 3","Empresas en solo lectura. Sus datos y pendientes se conservan."),
  ("Licencias contratadas: 1.180","Suma de vehículos máximos contratados por todas las empresas."),
  ("Licencias en uso: 964","Vehículos activos o en taller que ocupan cupo."),
  ("Vencen en 30 días: 5","Suscripciones cuya vigencia termina pronto.")]),
 ("j-empresas","Empresas","Listado con filtros por estado y plan. Solo el superadministrador crea empresas.","Empresas","list",{
  "cols":["Empresa","Plan","Estado","Licencias","Vigencia"],
  "rows":[["Transportes Ejemplo S.A.S.","Profesional","ACTIVA","18 / 25","31/10/2027"],
          ["Rutas Demo Ltda.","Esencial","PRUEBA","4 / 5","15/12/2026"],
          ["Viajes Ficticios S.A.S.","Inteligente","SUSPENDIDA","30 / 30","30/06/2027"]],
  "help":[("Agregar empresa","Crea la empresa con su configuración inicial. No existe alta pública: solo esta pantalla."),
          ("Filtro Estado","Muestra empresas en PRUEBA, ACTIVA, SUSPENDIDA o CANCELADA."),
          ("Columna Licencias","Vehículos que ocupan cupo / máximo contratado. Se calcula, no se edita aquí."),
          ("Acción: Suspender seleccionadas","Pide motivo y muestra el impacto antes de aplicar.")]}),
 ("j-empresa","Ficha de empresa","Datos básicos y pestañas. No muestra servicios, gastos, archivos ni GPS.","Empresas › Transportes Ejemplo S.A.S.","form",{
  "tabs":["Datos","Suscripción","Módulos","Uso","Auditoría"],
  "fields":[("Nombre","Transportes Ejemplo S.A.S.","Razón social o nombre comercial. Obligatorio."),
            ("NIT (opcional)","900.000.000-0","Identificación tributaria ficticia en este ejemplo. Debe ser única si se informa."),
            ("Zona horaria","America/Bogota","Se usa para mostrar fechas y calcular vencimientos. Los datos se guardan en UTC."),
            ("Uso actual","18 vehículos · 27 usuarios · última sync hace 4 min","Contadores agregados de solo lectura. La consola no accede a los registros operativos.")]}),
 ("j-suscripcion","Suscripción y licencias","Plan, cantidad máxima de vehículos, vigencia y estado. Todo cambio exige motivo.","Suscripciones › Transportes Ejemplo S.A.S.","form",{
  "tabs":["Suscripción","Historial"],
  "fields":[("Plan","Profesional ▾","Define los módulos disponibles. El cambio aplica de inmediato y queda auditado."),
            ("Máximo de vehículos","25","Licencias contratadas. Si es menor que el uso actual (18), se pide confirmación y no se desactiva ningún vehículo."),
            ("Inicio de vigencia","01/11/2026","Fecha desde la que la suscripción es válida."),
            ("Fin de vigencia","31/10/2027","Al vencer, la suscripción pasa a SUSPENDIDA automáticamente con motivo «vencimiento»."),
            ("Estado","ACTIVA ▾","PRUEBA, ACTIVA, SUSPENDIDA o CANCELADA. Ningún estado borra información."),
            ("Motivo del cambio *","Ampliación solicitada por el Dueño","Obligatorio. Se guarda con el valor anterior y el nuevo en el historial y la auditoría.")]}),
 ("j-suspender","Confirmar suspensión","Pantalla de confirmación con el impacto antes de suspender.","Suscripciones › Suspender","confirm",[
  ("Empresa: Viajes Ficticios S.A.S.","Empresa afectada por la acción."),
  ("Impacto: 30 vehículos y 41 usuarios pasan a solo lectura","Podrán consultar y exportar; no registrar operaciones nuevas."),
  ("Pendientes de sincronización se conservan","Los eventos que lleguen se guardan como «retenidos» y se aplican al reactivar."),
  ("No se elimina ningún dato","La suspensión nunca borra históricos, archivos ni posiciones."),
  ("Motivo *","Obligatorio; queda en la auditoría de suscripciones.")]),
 ("j-planes","Planes y módulos","Catálogo de planes y los módulos que incluye cada uno. Precios en validación.","Planes y módulos","list",{
  "cols":["Plan","Precio propuesto","Módulos","Estado"],
  "rows":[["Esencial","5.000 COP/veh/mes","Núcleo, Inspecciones, Documentos, Reportes","ACTIVO"],
          ["Profesional","10.000","+ GPS, Geocercas, Mantenimiento, Enlace pasajero","ACTIVO"],
          ["Inteligente","15.000","+ Voz, OCR, Asistente","ACTIVO"]],
  "help":[("Precio propuesto","Valor pendiente de validación comercial; no se usa para cobrar hasta su aprobación."),
          ("Módulos","Funcionalidades que se habilitan para las empresas con este plan. El backend los valida en cada operación."),
          ("Retirar plan","Un plan retirado no se asigna a nuevas empresas; las existentes lo conservan hasta un cambio.")]}),
 ("j-invitar","Invitar Dueño inicial","Crea la primera cuenta de la empresa mediante enlace de un solo uso.","Empresas › Invitar Dueño","form",{
  "tabs":["Invitación"],
  "fields":[("Correo del Dueño","dueno@empresa-ejemplo.co","Recibirá un enlace que expira en 72 h. No puede ser el correo de una cuenta staff."),
            ("Rol","Dueño (fijo)","La primera cuenta siempre es Dueño. Luego el Dueño invita al resto."),
            ("Enviar invitación","—","Envía el correo y registra la acción en auditoría. Se guarda solo una huella del enlace.")]}),
 ("j-staff","Personal NautilusTech","Cuentas internas y grupos de la consola.","Personal NautilusTech","list",{
  "cols":["Usuario","Grupo","MFA","Último acceso"],
  "rows":[["superadmin.demo","Superadministrador","Activo","Hoy 08:12"],
          ["soporte.demo","Soporte (solo lectura)","Activo","Ayer 17:40"]],
  "help":[("Grupo Superadministrador","Único que crea empresas y modifica planes, licencias y suscripciones."),
          ("Grupo Soporte","Solo lectura en la consola; datos de empresa solo con acceso concedido por el Dueño."),
          ("MFA","Obligatorio; sin MFA la cuenta no puede iniciar sesión.")]}),
 ("j-soporte","Accesos de soporte","Concesiones temporales otorgadas por los Dueños. Solo lectura en la consola.","Accesos de soporte","list",{
  "cols":["Empresa","Personal","Concedido por","Expira","Estado"],
  "rows":[["Transportes Ejemplo S.A.S.","soporte.demo","Dueño","29/11/2026 18:00","Vigente"]],
  "help":[("Concedido por","Solo el Dueño de la empresa puede conceder el acceso, desde su panel."),
          ("Expira","Al vencer, el acceso termina automáticamente."),
          ("Estado","Vigente, vencido o revocado. Cada consulta durante el acceso queda auditada.")]}),
 ("j-auditoria","Historial y auditoría","Registro de solo lectura de licencias, suscripciones, permisos y accesos administrativos.","Auditoría","list",{
  "cols":["Fecha","Actor","Categoría","Acción","Detalle"],
  "rows":[["28/11/2026 09:14","superadmin.demo","LICENSE","Cambio de máximo","20 → 25 · Ampliación solicitada"],
          ["28/11/2026 08:12","superadmin.demo","ADMIN_ACCESS","Inicio de sesión","MFA correcto"],
          ["27/11/2026 16:02","desconocido","ADMIN_ACCESS","Intento fallido","Usuario inexistente"]],
  "help":[("Categoría","LICENSE, SUBSCRIPTION, PERMISSION, ADMIN_ACCESS o SUPPORT_ACCESS."),
          ("Detalle","Valor anterior, valor nuevo y motivo. Nunca incluye contraseñas ni tokens."),
          ("Solo lectura","Nadie puede editar ni borrar registros de auditoría, tampoco el superadministrador.")]}),
]

ACTIVE = {"j-inicio":"Inicio","j-empresas":"Empresas","j-empresa":"Empresas","j-suscripcion":"Suscripciones y licencias",
          "j-suspender":"Suscripciones y licencias","j-planes":"Planes y módulos","j-invitar":"Invitaciones",
          "j-staff":"Personal NautilusTech","j-soporte":"Accesos de soporte","j-auditoria":"Auditoría",
          "c-inicio":"Inicio","c-precios":"Planes y módulos","c-ficha":"Suscripciones y licencias","c-descuentos":"Descuentos y promociones",
          "c-pagos":"Cobros y pagos","c-cuotas":"Cuotas y consumo"}
uid = [0]
def help_btn(label, text):
    uid[0] += 1
    hid = f"h{uid[0]}"
    return (f'<details class="hp"><summary aria-label="Ayuda: {esc(label)}" title="{esc(text)}" '
            f'aria-describedby="{hid}">?</summary><span role="tooltip" id="{hid}">{esc(text)}</span></details>')

def phone(sid, title, desc, badge, items, cls="screen"):
    out = [f'<section id="{sid}"><h3>{esc(title)}</h3><p>{esc(desc)}</p>']
    if badge: out.append(f'<p class="badge" title="Este módulo depende del plan contratado">{esc(badge)}</p>')
    out.append(f'<div class="{cls}"><div class="brand">◉ FleetFlow AI</div><h4>{esc(title)}</h4>')
    for label, text, kind in items:
        out.append(f'<div class="item k-{kind}"><span>{esc(label)}</span>{help_btn(label, text)}</div>')
    out.append(f'</div><small>Prototipo conceptual · datos ficticios · {esc(title)}</small></section>')
    return "".join(out)

def jz(sid, title, desc, crumb, kind, content):
    o = [f'<section class="wide" id="{sid}"><h3>{esc(title)}</h3><p>{esc(desc)}</p><div class="jz">']
    o.append('<aside class="jz-side"><div class="jz-logo">◉ FleetFlow AI<small>Plataforma</small></div><nav>'
             + "".join(f'<span{" class=on" if n == ACTIVE.get(sid) else ""}>{esc(n)}</span>' for n in
                       ["Inicio","Empresas","Suscripciones y licencias","Planes y módulos","Descuentos y promociones","Cobros y pagos","Cuotas y consumo","Invitaciones","Personal NautilusTech","Accesos de soporte","Auditoría"])
             + '</nav></aside>')
    o.append(f'<div class="jz-main"><div class="jz-top"><span>{esc(crumb)}</span><span class="env" title="Entorno actual: evita cambios por error en producción">STAGING</span>'
             '<span>superadmin.demo ▾</span></div><div class="jz-body">')
    if kind == "login":
        o.append('<div class="jz-card jz-login"><div class="jz-logo dark">◉ FleetFlow AI · Plataforma</div>')
        for label, text in content:
            o.append(f'<div class="jz-field"><label>{esc(label)} {help_btn(label,text)}</label><div class="inp"></div><small class="ht">{esc(text)}</small></div>')
        o.append('<div class="jz-btn">Iniciar sesión</div></div>')
    elif kind == "dashboard":
        o.append('<div class="jz-kpis">')
        for label, text in content:
            v, _, n = label.partition(": ")
            o.append(f'<div class="jz-card kpi"><b>{esc(n)}</b><span>{esc(v)} {help_btn(label,text)}</span></div>')
        o.append('</div>')
    elif kind == "list":
        o.append('<div class="jz-card"><div class="jz-tools"><span class="jz-btn">+ Agregar</span><span class="flt">Filtros: Estado ▾ Plan ▾</span>'
                 '<span class="flt">Acción: — ▾</span></div><table><thead><tr>'
                 + "".join(f"<th>{esc(c)}</th>" for c in content["cols"]) + '</tr></thead><tbody>')
        for r in content["rows"]:
            o.append("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>")
        o.append('</tbody></table><dl class="jz-help">')
        for label, text in content["help"]:
            o.append(f'<dt>{esc(label)} {help_btn(label,text)}</dt><dd>{esc(text)}</dd>')
        o.append('</dl></div>')
    elif kind == "form":
        o.append('<div class="jz-card"><div class="jz-tabs">' + "".join(
            f'<span{" class=on" if i==0 else ""}>{esc(t)}</span>' for i,t in enumerate(content["tabs"])) + '</div>')
        for label, val, text in content["fields"]:
            o.append(f'<div class="jz-field"><label>{esc(label)} {help_btn(label,text)}</label><div class="inp">{esc(val)}</div><small class="ht">{esc(text)}</small></div>')
        o.append('<div class="jz-actions"><span class="jz-btn">Guardar</span><span class="jz-btn sec">Guardar y continuar</span></div></div>')
    elif kind == "confirm":
        o.append('<div class="jz-card warn"><h4>¿Suspender la suscripción?</h4><ul>')
        for label, text in content:
            o.append(f'<li>{esc(label)} {help_btn(label,text)}</li>')
        o.append('</ul><div class="inp"></div><div class="jz-actions"><span class="jz-btn danger">Sí, suspender</span><span class="jz-btn sec">Cancelar</span></div></div>')
    o.append(f'</div></div></div><small>Prototipo conceptual de la consola Django Admin + Jazzmin con marca FleetFlow AI · datos ficticios · {esc(title)}</small></section>')
    return "".join(o)

CSS = """
:root{--navy:#102b3f;--teal:#087f5b;--mint:#40d9b1;--bg:#f5f7fa;--tx:#172b3a;--mu:#526575;--bd:#dce4ea;--card:#fff;--err:#b42318;--warn:#946200}
@media (prefers-color-scheme:dark){:root{--bg:#10202d;--tx:#f2f6fa;--mu:#a9bccb;--bd:#2f4a5c;--card:#203747}}
*{box-sizing:border-box}body{font:16px/1.45 system-ui,"Segoe UI",sans-serif;background:var(--bg);color:var(--tx);max-width:1180px;margin:auto;padding:24px}
h1,h2{color:var(--tx)}h2{margin-top:40px;border-bottom:2px solid var(--teal);padding-bottom:6px}
nav.toc{background:var(--card);border:1px solid var(--bd);border-radius:16px;padding:14px 20px}nav.toc a{color:var(--teal);margin-right:14px}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:24px}
section{background:var(--card);padding:20px;border-radius:16px;border:1px solid var(--bd)}section.wide{grid-column:1/-1}
section>p{color:var(--mu);margin:.3em 0 .8em}
.screen{background:var(--navy);color:#fff;border-radius:20px;padding:20px;min-height:270px}
.brand{color:var(--mint);font-weight:bold;font-size:20px}
.item{background:#20445b;padding:12px;margin:10px 0;border-radius:10px;display:flex;justify-content:space-between;align-items:flex-start;gap:8px}
.k-btn{background:var(--teal)}.k-warn{background:#5c4a10}.k-danger{background:#6b1f19}.k-ok{background:#1d5446}.k-field{background:#163648;border:1px solid #3d6a85}.k-ro{background:#2b3f4d;color:#cfe0ea}
.badge{display:inline-block;background:var(--mint);color:var(--navy);font-weight:600;border-radius:99px;padding:2px 10px;font-size:13px}
details.hp{position:relative;font-size:13px;flex-shrink:0}
details.hp summary{list-style:none;cursor:pointer;width:24px;height:24px;border-radius:50%;border:1px solid currentColor;display:inline-grid;place-items:center;font-weight:700;color:var(--mint)}
details.hp summary::-webkit-details-marker{display:none}
details.hp summary:focus-visible{outline:3px solid var(--mint);outline-offset:2px}
details.hp span{position:absolute;right:0;top:30px;z-index:5;width:240px;background:#0b1c28;color:#f2f6fa;border:1px solid var(--mint);border-radius:10px;padding:10px;box-shadow:0 6px 20px #0006}
small{color:var(--mu)}
.jz{display:flex;border:1px solid var(--bd);border-radius:14px;overflow:hidden;min-height:330px;font-size:14px;background:#f4f6f9;color:#172b3a}
.jz-side{width:210px;background:var(--navy);color:#cfe0ea;padding:14px 0;flex-shrink:0}
.jz-side nav span{display:block;padding:8px 16px}.jz-side nav span.on{background:#087f5b;color:#fff;border-left:4px solid var(--mint)}
.jz-logo{color:var(--mint);font-weight:700;padding:0 16px 12px;font-size:16px}.jz-logo small{display:block;color:#cfe0ea;font-weight:400}
.jz-logo.dark{color:var(--navy);padding:0 0 12px}
.jz-main{flex:1;min-width:0}.jz-top{background:#fff;border-bottom:1px solid #dce4ea;padding:10px 16px;display:flex;justify-content:space-between;gap:12px;color:#526575}
.env{background:#946200;color:#fff;border-radius:6px;padding:0 8px;font-weight:700}
.jz-body{padding:16px}.jz-card{background:#fff;border:1px solid #dce4ea;border-radius:12px;padding:16px;margin-bottom:12px}
.jz-card details.hp summary{color:var(--teal)}
.jz details.hp span{left:30px;right:auto;top:-4px}
.jz-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}.kpi b{display:block;font-size:26px;color:var(--navy)}
.jz-tools{display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin-bottom:10px}.flt{border:1px solid #dce4ea;border-radius:8px;padding:4px 10px;color:#526575}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:8px;border-bottom:1px solid #dce4ea}th{background:#eef3f6}
.jz-help{margin:14px 0 0;display:grid;grid-template-columns:max-content 1fr;gap:6px 14px;color:#526575}.jz-help dt{font-weight:600;color:#172b3a;display:flex;gap:6px}
.jz-tabs{display:flex;gap:4px;border-bottom:1px solid #dce4ea;margin-bottom:12px}.jz-tabs span{padding:6px 12px}.jz-tabs .on{border-bottom:3px solid var(--teal);font-weight:600}
.jz-field{margin-bottom:12px}.jz-field label{font-weight:600;display:flex;gap:6px;align-items:center}
.inp{border:1px solid #b9c7d1;border-radius:8px;padding:7px 10px;min-height:36px;background:#fff;margin:4px 0}
.ht{display:block;color:#526575;font-size:12.5px}
.jz-btn{display:inline-block;background:var(--teal);color:#fff;border-radius:8px;padding:7px 14px;font-weight:600}.jz-btn.sec{background:#dce4ea;color:#172b3a}.jz-btn.danger{background:#b42318}
.jz-actions{display:flex;gap:10px;margin-top:10px}.jz-login{max-width:380px;margin:auto}.warn{border-left:5px solid #b42318}
.note{background:var(--card);border-left:5px solid var(--teal);padding:12px 16px;border-radius:8px}
@media (max-width:700px){.jz{flex-direction:column}.jz-side{width:auto}.jz-side nav{display:flex;overflow:auto}.jz-help{grid-template-columns:1fr}}
"""

parts = [f'<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
         f'<title>Manual FleetFlow AI v0.3</title><style>{CSS}</style></head><body>',
 '<h1>FleetFlow AI · Manual ilustrado <small>v0.3 · 2026-11-29</small></h1>',
 '<p class="note">Prototipos HTML de referencia con <b>datos ficticios</b>. No son capturas reales ni controles conectados. '
 'Cada <b>?</b> tiene su propia ayuda: se abre con clic, toque o teclado (Enter/Espacio) y muestra un tooltip al pasar el cursor. '
 'El manual se actualizará con capturas reales en cada sprint. Funciones marcadas con insignia dependen del plan contratado.</p>',
 '<nav class="toc" aria-label="Contenido"><a href="#app">1. App móvil</a><a href="#panel">2. Panel empresarial</a>'
 '<a href="#consola">3. Consola de superadministración (Jazzmin)</a><a href="#glosario">4. Glosario de licencias</a><a href="#capturas">5. Capturas reales (Sprint 01)</a><a href="#movil">6. App móvil real (Sprint 02)</a><a href="#servicios">7. Servicios y flota (Sprint 03)</a><a href="#gastos">8. Gastos, anticipos y liquidaciones (Sprint 04)</a><a href="#comercial">9. Modelo comercial (prototipo)</a></nav>',
 '<h2 id="app">1. App móvil (conductor)</h2><main>', *[phone(*s) for s in MOBILE], '</main>',
 '<h2 id="panel">2. Panel empresarial (web)</h2><p>Para Dueño, Administrador, Despachador, Financiero y Auditor. Es independiente de la consola de NautilusTech: los usuarios de empresa no tienen acceso al Django Admin.</p><main>',
 *[phone(*s) for s in PANEL], '</main>',
 '<h2 id="consola">3. Consola de superadministración (Django Admin + Jazzmin)</h2>'
 '<p>Exclusiva del personal de NautilusTech, con MFA obligatorio. Solo aquí se crean empresas, se asignan planes, se fija la cantidad máxima de vehículos y se activan o suspenden suscripciones. '
 'La consola no muestra servicios, gastos, archivos ni posiciones GPS de las empresas.</p><main>',
 *[jz(*s) for s in JZ], '</main>',
 '<h2 id="glosario">4. Glosario de licencias y plataforma</h2><section class="wide"><dl class="jz-help">',
]
GLOS = [("Licencia","Cupo para un vehículo activo o en taller."),("Licencias en uso","Vehículos que hoy ocupan cupo."),
 ("Máximo de vehículos","Cupos contratados por la empresa; solo NautilusTech lo modifica."),("Plan","Conjunto de módulos contratados."),
 ("Módulo","Funcionalidad que se habilita por plan (por ejemplo, GPS o Voz)."),("Suspender","Deja la empresa en solo lectura sin borrar datos ni pendientes."),
 ("Reactivar","Restablece la operación y aplica los pendientes retenidos."),("Retenido","Pendiente recibido y guardado por el servidor mientras la empresa está suspendida."),
 ("Invitación","Enlace de un solo uso para crear una cuenta; no existe registro público."),("Acceso de soporte","Permiso temporal de solo lectura que concede el Dueño a NautilusTech.")]
for a,b in GLOS: parts.append(f'<dt>{esc(a)}</dt><dd>{esc(b)}</dd>')
REAL = [
    ("consola-login-light.png", "Consola: inicio de sesión con MFA (tema claro)"),
    ("consola-inicio-dark.png", "Consola: inicio de plataforma con indicadores (tema oscuro)"),
    ("consola-empresas-light.png", "Consola: empresas con plan, estado y licencias"),
    ("consola-crear-empresa.png", "Consola: crear empresa, plan, licencias e invitación del Dueño, con ayuda abierta"),
    ("consola-suscripcion.png", "Consola: suscripción y licencias con motivo obligatorio"),
    ("consola-confirmar-suspension.png", "Consola: confirmación de suspensión con impacto"),
    ("consola-auditoria.png", "Consola: auditoría de accesos y cambios"),
    ("panel-login-light.png", "Panel: ingresar (sin registro público)"),
    ("panel-dashboard-dark.png", "Panel: dashboard del Dueño (tema oscuro)"),
    ("panel-suscripcion-light.png", "Panel: suscripción y licencias de solo lectura"),
    ("panel-usuarios-ayuda.png", "Panel: usuarios con ayuda contextual de roles"),
    ("panel-conductor.png", "Panel: menú limitado del Conductor"),
    ("panel-suspendida.png", "Panel: empresa suspendida en solo lectura"),
    ("panel-movil.png", "Panel: vista móvil"),
]
parts.append('</dl></section>')
parts.append('<h2 id="capturas">5. Capturas reales del Sprint 01</h2><p>Tomadas por las pruebas end-to-end (Playwright) sobre el sistema en ejecución con datos ficticios. Reemplazan progresivamente a los prototipos de las secciones 2 y 3.</p><main>')
for f, cap in REAL:
    parts.append(f'<section><h3>{esc(cap)}</h3><img src="sprint-01/evidencias/{f}" alt="{esc(cap)}" loading="lazy" style="width:100%;border-radius:12px;border:1px solid var(--bd)"></section>')
parts.append('</main>')
MOBILE_REAL = [
    ("app-login.png", "Ingresar: sin registro público; la primera vez requiere conexión"),
    ("app-inicio-sincronizado.png", "Inicio con la barra de sincronización permanente"),
    ("app-ayuda-novedad.png", "Ayuda contextual «?» en hoja inferior"),
    ("app-formulario-novedad.png", "Reportar novedad (funciona sin señal)"),
    ("app-novedad-pendiente-sin-red.png", "Sin conexión: la novedad queda guardada y pendiente"),
    ("app-centro-sincronizacion-sin-red.png", "Centro de sincronización sin conexión"),
    ("app-centro-sincronizacion-enviado.png", "Al volver la red: enviado y confirmado por el servidor"),
    ("app-novedad-enviada.png", "Novedad confirmada (✓ Enviada)"),
    ("app-inicio-oscuro.png", "Tema oscuro"),
    ("panel-dispositivos.png", "Panel: dispositivos y último estado reportado"),
]
parts.append('<h2 id="movil">6. App móvil real (Sprint 02)</h2><p>Capturas del APK de Android en un emulador, contra el servidor de desarrollo y con datos ficticios. Recorrido: novedad registrada sin red, pendiente en el teléfono y enviada al volver la conexión.</p><main>')
for f, cap in MOBILE_REAL:
    parts.append(f'<section><h3>{esc(cap)}</h3><img src="sprint-02/evidencias/{f}" alt="{esc(cap)}" loading="lazy" style="width:100%;max-width:360px;border-radius:12px;border:1px solid var(--bd)"></section>')
parts.append('</main>')
S3 = [
    ("panel-vehiculos.png", "Panel: vehículos con contador de licencias y ayuda abierta", "100%"),
    ("panel-servicios.png", "Panel: agenda de servicios", "100%"),
    ("panel-servicio-detalle.png", "Panel: servicio hecho desde la app sin señal (historial «App», odómetro y paradas)", "100%"),
    ("panel-conductores.png", "Panel: conductores y vencimiento de licencia", "100%"),
    ("panel-inspecciones.png", "Panel: inspecciones y hallazgos críticos", "100%"),
    ("app-mis-servicios.png", "App: mis servicios asignados", "360px"),
    ("app-servicio-asignado-sin-red.png", "App: servicio asignado, sin conexión", "360px"),
    ("app-inspeccion.png", "App: inspección antes de salir", "360px"),
    ("app-servicio-cierre-sin-red.png", "App: cierre con odómetro final, sin conexión", "360px"),
    ("app-servicio-finalizado-pendiente.png", "App: servicio finalizado y pendiente de envío", "360px"),
    ("app-mis-servicios-final.png", "App: al volver la red, el servidor confirma «Finalizado»", "360px"),
]
parts.append('<h2 id="servicios">7. Servicios y flota (Sprint 03)</h2><p>Capturas reales: el despachador programa y asigna en el panel; el conductor inspecciona, sale, recoge y cierra el servicio sin señal; al volver la red todo queda confirmado en el servidor.</p><main>')
for f, cap, w in S3:
    parts.append(f'<section><h3>{esc(cap)}</h3><img src="sprint-03/evidencias/{f}" alt="{esc(cap)}" loading="lazy" style="width:100%;max-width:{w};border-radius:12px;border:1px solid var(--bd)"></section>')
parts.append('</main>')
S4 = [
    ("app-gasto-combustible-sin-red.png", "App: registrar combustible sin conexión, con foto del comprobante", "360px"),
    ("app-gastos-pendiente-envio.png", "App: gasto guardado en el teléfono, pendiente de envío", "360px"),
    ("app-gastos-sincronizado.png", "App: al volver la red, el gasto queda «Pendiente de aprobación»", "360px"),
    ("panel-gastos.png", "Panel: gastos por aprobar, con la foto enviada desde la app y un posible duplicado", "100%"),
    ("panel-anticipos.png", "Panel: anticipos entregados a conductores", "100%"),
    ("panel-liquidaciones.png", "Panel: liquidaciones con su saldo", "100%"),
    ("panel-liquidacion-detalle.png", "Panel: detalle de la liquidación y cierre", "100%"),
    ("app-gasto-aprobado.png", "App: el conductor ve el gasto aprobado y su saldo estimado", "360px"),
]
GLOSARIO_S4 = [
    ("Gasto", "Dinero pagado durante la operación: combustible, peajes, alimentación, parqueadero, etc. Se registra en pesos enteros."),
    ("Comprobante", "Foto de la factura o recibo. Algunas categorías lo exigen para poder aprobar el gasto. Se guarda en el teléfono y se sube solo cuando hay señal."),
    ("Pendiente de envío", "El gasto está guardado en el teléfono y todavía no llega al servidor. No se pierde aunque apagues el teléfono."),
    ("Pendiente de aprobación", "El gasto ya está en el servidor y espera que el área financiera lo revise."),
    ("Rechazado / Anulado", "Rechazar y anular siempre exigen un motivo, que el conductor ve en la app. Un gasto aprobado no se edita: se anula y se registra uno nuevo."),
    ("Anticipo", "Dinero que la empresa entrega al conductor antes del viaje. No es un costo: se descuenta en la liquidación."),
    ("Liquidación", "Cierre de cuentas de un conductor en un periodo: anticipos menos gastos aprobados. Si el saldo es positivo, el conductor devuelve; si es negativo, la empresa reembolsa. No se cierra con gastos pendientes."),
    ("Posible duplicado", "Mismo vehículo, valor, categoría y día. Se marca para revisión; nunca se borra solo."),
]
parts.append('<h2 id="gastos">8. Gastos, anticipos y liquidaciones (Sprint 04)</h2><p>El conductor registra gastos y combustible sin señal y adjunta la foto del comprobante. El área financiera aprueba o rechaza en el panel, entrega anticipos y cierra liquidaciones. Nadie aprueba sus propios gastos.</p><dl>')
for t, d in GLOSARIO_S4:
    parts.append(f'<dt><strong>{esc(t)}</strong></dt><dd>{esc(d)}</dd>')
parts.append('</dl><main>')
for f, cap, w in S4:
    parts.append(f'<section><h3>{esc(cap)}</h3><img src="sprint-04/evidencias/{f}" alt="{esc(cap)}" loading="lazy" style="width:100%;max-width:{w};border-radius:12px;border:1px solid var(--bd)"></section>')
COMERCIAL_JZ = [
    ("c-inicio", "Inicio comercial", "Indicadores del negocio de NautilusTech. No muestra datos operativos de las empresas.", "Inicio", "dashboard", [
        ("Ingreso recurrente mensual: $ 4.230.000", "MRR: suma del valor mensual neto de las suscripciones activas y con pago pendiente. No incluye pruebas gratuitas ni es lo mismo que pagos recibidos."),
        ("Ingreso recurrente anual: $ 50.760.000", "ARR = MRR × 12."),
        ("Empresas activas: 14", "Suscripciones ACTIVA o con pago pendiente."),
        ("En prueba: 3", "Empresas en los 30 días de prueba. Dos terminan esta semana."),
        ("Suspendidas o vencidas: 1", "Solo lectura; sus datos y pendientes se conservan."),
        ("Vehículos contratados: 186", "Suma de cupos contratados. Activos: 171; cupos libres: 15."),
        ("Pagos pendientes: $ 640.000", "Periodos vencidos sin pago, dentro de la gracia."),
        ("Consumo IA y mapas: $ 182.000", "Costo estimado del mes según el consumo registrado."),
    ]),
    ("c-precios", "Planes, precios y módulos", "Cada plan define sus módulos y su precio por vehículo. El precio se versiona: una versión usada nunca se edita.", "Planes y módulos › Profesional", "form", {
        "tabs": ["Datos", "Módulos", "Precios", "Historial"],
        "fields": [
            ("Nombre del plan", "Profesional", "Así lo ven las empresas en su panel."),
            ("Precio por vehículo vigente", "$ 30.000 / mes desde 01/12/2026", "Valor mensual de cada cupo. Para cambiarlo, crea una versión nueva con fecha de inicio y motivo; las anteriores quedan en el historial."),
            ("Módulos incluidos", "Núcleo, Inspecciones, Documentos, Mantenimiento, Reportes, Anticipos y liquidaciones, Reportes avanzados, GPS, Geocercas, Enlace a pasajero", "Funciones que se habilitan con este plan. Quitar un módulo deja los datos existentes en solo lectura."),
            ("Días de prueba", "30", "Duración de la prueba gratuita para nuevas empresas. Configurable."),
            ("Días de gracia", "10", "Días en que la empresa sigue operando normalmente después del vencimiento de un pago."),
        ]}),
    ("c-ficha", "Ficha de suscripción", "Plan, precio pactado, cupos, descuentos, cobros, consumo e historial de una empresa. Todo cambio pide motivo y queda en auditoría.", "Suscripciones › Transportes Ejemplo S.A.S.", "form", {
        "tabs": ["Datos", "Plan y precio", "Licencias", "Descuentos y promociones", "Cobros y pagos", "Consumo", "Historial"],
        "fields": [
            ("Plan", "Profesional", "Plan contratado. Un único plan por empresa."),
            ("Precio por vehículo", "$ 30.000 (lista)", "Precio de lista vigente al contratar, o precio especial autorizado por NautilusTech."),
            ("Máximo de vehículos", "20", "Cupos contratados: es lo que se cobra cada mes, no los vehículos en uso."),
            ("Descuento aplicado", "Personalizado autorizado · 5 %", "Solo descuentos aprobados y activos. Se aplica a lo sumo uno por periodo. Los de volumen siguen inactivos."),
            ("Valor mensual estimado", "$ 570.000 antes de impuestos", "20 × $30.000 = $600.000; menos 5 % = $570.000. Redondeo al peso una vez por periodo."),
            ("Estado", "ACTIVA", "Prueba, activa, pago pendiente, vencida, suspendida o cancelada. Ninguno borra datos."),
            ("Motivo del cambio", "", "Obligatorio. Queda en el historial y en la auditoría."),
        ]}),
    ("c-descuentos", "Descuentos y promociones", "Los descuentos por volumen y las promociones se crean inactivos. Activarlos requiere aprobación y muestra su impacto.", "Descuentos y promociones", "list", {
        "cols": ["Nombre", "Tipo", "Vehículos", "Porcentaje", "Estado", "Aprobó"],
        "rows": [["Volumen 10–24", "Volumen", "10–24", "5 %", "Inactivo", "—"],
                 ["Volumen 25–49", "Volumen", "25–49", "10 %", "Inactivo", "—"],
                 ["Lanzamiento Medellín", "Promoción", "—", "1 mes gratis", "Inactivo", "—"]],
        "help": [("Inactivo", "No se aplica a ningún cobro hasta que se apruebe y active."),
                 ("Tramos", "Revisa que con más vehículos nunca se pague menos que con el máximo del tramo anterior.")]}),
    ("c-pagos", "Cobros y pagos", "Estado de cuenta interno por empresa. No es factura electrónica DIAN.", "Cobros y pagos › Transportes Ejemplo S.A.S.", "list", {
        "cols": ["Periodo", "Vehículos", "Bruto", "Descuento", "Neto", "Estado", "Pagos"],
        "rows": [["Dic 2026", "20", "$ 600.000", "$ 30.000", "$ 570.000", "Emitido · vence 05/12", "—"],
                 ["Nov 2026", "20", "$ 600.000", "$ 30.000", "$ 570.000", "Pagado", "Transferencia · ref. 4411"]],
        "help": [("Periodo de cobro", "Copia inmutable del precio, cupos y descuento aplicados ese mes. No se cobra dos veces el mismo mes."),
                 ("Registrar pago", "Monto, fecha, método y referencia. Un pago se anula con motivo, nunca se borra.")]}),
    ("c-cuotas", "Cuotas y consumo", "Consumo de IA y mapas por empresa frente a su cuota mensual.", "Cuotas y consumo", "list", {
        "cols": ["Empresa", "Plan", "Métrica", "Usado", "Cuota", "Costo estimado"],
        "rows": [["Viajes Demo S.A.S.", "Inteligente AI", "Lectura de facturas", "312 páginas", "400", "$ 46.800"],
                 ["Viajes Demo S.A.S.", "Inteligente AI", "Gastos por voz", "95 min", "150", "$ 19.000"]],
        "help": [("Cuota", "Consumo incluido por mes. Al agotarse, la IA se pausa; el registro manual sigue funcionando."),
                 ("Valores", "Cuotas pendientes de dimensionar con costos reales.")]}),
]
PANEL_COMERCIAL = [
    ("p-suscripcion", "Panel: Suscripción y licencias", "Lo que ve el Dueño. Es solo lectura: los cambios se solicitan a NautilusTech.", "Profesional", [
        ("Plan Profesional · $30.000 por vehículo", "Precio mensual de cada cupo contratado.", "ro"),
        ("Licencias: 18 de 20 en uso", "Vehículos activos o en taller frente a los cupos contratados.", "ok"),
        ("Valor mensual estimado: $570.000", "20 × $30.000 − 5 % de descuento autorizado, antes de impuestos.", "ro"),
        ("Estado de cuenta: diciembre emitido, vence 05/12", "Periodos y pagos registrados por NautilusTech. No es factura electrónica.", "ro"),
        ("Con Inteligente AI: voz, OCR, asistente", "Funciones que agregaría el plan siguiente.", "field"),
        ("Solicitar cambio", "Envía tu solicitud a NautilusTech. No cambia nada hasta que la atiendan.", "btn"),
    ]),
    ("p-bloqueado", "Panel: función no incluida", "Las funciones de un plan superior se muestran con candado y la ayuda dice qué plan las habilita.", "Esencial", [
        ("🔒 Anticipos · Disponible en Profesional", "Registrar anticipos y liquidar conductores requiere el plan Profesional o superior.", "warn"),
        ("🔒 Mapa · Disponible en Profesional", "GPS desde el celular y mapa en vivo requieren el plan Profesional o superior.", "warn"),
        ("Pago pendiente: gracia hasta el 15/12", "Tu operación sigue normal. Al terminar la gracia, la cuenta queda en solo lectura sin borrar datos.", "warn"),
    ]),
]
parts.append('</main>')
parts.append('<h2 id="comercial">9. Modelo comercial (prototipo, pendiente de aprobación)</h2>'
             '<p class="note">Prototipos de las pantallas propuestas en ADR-024 a partir de <code>06-modelo-comercial-licenciamiento.md</code>. '
             '<b>No están implementadas</b>: se reemplazarán por capturas reales cuando se construyan. Datos ficticios.</p><main>')
for c in COMERCIAL_JZ:
    parts.append(jz(*c))
for c in PANEL_COMERCIAL:
    parts.append(phone(*c))
parts.append('</main></body></html>')
open(OUT,"w",encoding="utf-8").write("".join(parts))
print("ok", uid[0], "ayudas")
