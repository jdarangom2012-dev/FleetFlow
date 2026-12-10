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
 ("m-login","Login","Acceso con cuenta existente. No hay registro público: la empresa crea la cuenta y te envía usuario y contraseña temporal (por ejemplo, por WhatsApp).",None,[
  ("Usuario o correo","El usuario que te envió tu empresa (ejemplo: carlos.rios) o tu correo si lo tienes.","field"),
  ("Contraseña","Mínimo 12 caracteres. Usa el ojo para mostrarla u ocultarla. Los errores no dicen si el correo existe.","field"),
  ("Ingresar","Valida tus datos en línea. Sin conexión solo entra una sesión ya autenticada en las últimas 72 h (propuesta).","btn"),
  ("Recuperar contraseña","Envía un enlace temporal a tu correo si la cuenta existe.","item"),
  ("¿No tienes cuenta? Pídela a tu empresa","FleetFlow no permite crear cuentas ni empresas por cuenta propia. El administrador de tu empresa la crea.","item")]),
 ("m-clave","Crea tu contraseña","Aparece la primera vez que entras con la contraseña temporal, o después de que el administrador te dio una nueva.",None,[
  ("Nueva contraseña","Mínimo 12 caracteres. Puede ser una frase fácil de recordar, por ejemplo: mi-bus-azul-de-buga.","field"),
  ("Repítela","Debe ser igual a la anterior.","field"),
  ("Guardar y entrar","Guarda tu contraseña; la temporal deja de servir y entras a la app sin pasar por el panel web.","btn")]),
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
 ("p-usuarios","Usuarios","Crea las personas de tu empresa (también conductores sin correo) y envíales sus datos de acceso por WhatsApp. No existe registro libre.",None,[
  ("Crear persona","Nombre, roles, celular y, si quieres, usuario, correo y últimos 4 dígitos del documento. El conductor queda también en Conductores.","btn"),
  ("Datos de acceso (solo una vez)","Usuario y contraseña temporal generada por el sistema. Envíalos con «Enviar por WhatsApp» o «Copiar mensaje»; no se vuelven a mostrar.","warn"),
  ("Nueva contraseña temporal","Si la persona olvidó su contraseña. Cierra su sesión del celular. No aplica a Dueños, Administradores ni a quien trabaja en otra empresa (eso lo hace NautilusTech).","btn"),
  ("O invitar por correo","Opción secundaria para quien usa correo: enlace de un solo uso que vence en 72 h.","item"),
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
          "j-staff":"Personal NautilusTech","j-soporte":"Accesos de soporte","j-auditoria":"Auditoría"}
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
 '<a href="#consola">3. Consola de superadministración (Jazzmin)</a><a href="#glosario">4. Glosario de licencias</a><a href="#capturas">5. Capturas reales (Sprint 01)</a><a href="#movil">6. App móvil real (Sprint 02)</a><a href="#servicios">7. Servicios y flota (Sprint 03)</a><a href="#gastos">8. Gastos, anticipos y liquidaciones (Sprint 04)</a><a href="#comercial">9. Modelo comercial (Sprint 05)</a><a href="#reportes">10. Dashboard y reportes (Sprint 06)</a></nav>',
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
S5 = [
    ("consola-inicio-comercial.png", "Consola: inicio comercial (MRR, por cobrar, pruebas y distribución por plan)", [
        ("MRR", "Valor mensual neto de empresas activas y con pago pendiente. No incluye pruebas y no es lo mismo que pagos recibidos."),
        ("Por cobrar", "Saldo de los periodos emitidos que faltan por pagar.")]),
    ("consola-precios.png", "Consola: versiones de precio", [
        ("Versión de precio", "Para cambiar un precio se crea otra versión desde hoy o una fecha futura, con motivo. Las anteriores no se editan ni se borran.")]),
    ("consola-suscripcion.png", "Consola: ficha de suscripción, plan y licencias", [
        ("Máximo de vehículos", "Cupos contratados: es lo que se cobra cada mes, no los vehículos en uso."),
        ("Motivo del cambio", "Obligatorio. Queda en el historial y en la auditoría.")]),
    ("consola-suscripcion-precio.png", "Consola: ficha de suscripción, precio y cobro", [
        ("Origen del precio", "De lista o especial, pactado con la empresa. El precio pactado se respeta aunque cambie la lista."),
        ("Días de gracia", "Días en que la empresa opera normalmente después de vencer un pago.")]),
    ("consola-descuento-impacto.png", "Consola: activar un descuento muestra su impacto y pide motivo", [
        ("Descuento por volumen", "Cada vehículo recibe el porcentaje de su tramo, así agregar uno nunca baja el total. Nace inactivo.")]),
    ("consola-cobros.png", "Consola: periodos de cobro", [
        ("Periodo de cobro", "Copia fija del precio, los cupos y el beneficio de ese mes. Se anula con motivo, nunca se borra. No es factura electrónica.")]),
    ("consola-registrar-pago.png", "Consola: registrar un pago, con su ayuda abierta", [
        ("Referencia", "Número de transacción o recibo. Evita registrar dos veces el mismo pago.")]),
    ("consola-cuotas.png", "Consola: cuotas de IA y mapas", [
        ("Cuota", "Límite mensual por vehículo contratado. Al agotarse se pausa la función; el registro manual sigue.")]),
    ("panel-suscripcion.png", "Panel: suscripción, valor mensual y estado de cuenta del Dueño", [
        ("Valor mensual estimado", "Vehículos contratados por el precio del plan, menos el beneficio vigente, antes de impuestos."),
        ("Estado de cuenta", "Meses cobrados y pagos que registró NautilusTech. No es factura electrónica.")]),
    ("panel-funcion-no-incluida.png", "Panel: función de un plan superior", [
        ("Candado", "Función de un plan superior. La ayuda dice qué plan la habilita; lo ya registrado se sigue consultando.")]),
]
ESTADOS = [
    ("Prueba", "30 días gratis, configurables. Al terminar sin contratar queda vencida."),
    ("Activa", "Operación normal."),
    ("Pago pendiente", "Un periodo venció sin pago. Opera normal hasta cumplir los días de gracia; el Dueño y el área financiera ven un aviso."),
    ("Vencida", "Terminó la prueba, la vigencia o la gracia. Solo lectura y exportación; lo que llegue de los teléfonos se guarda y se aplica al reactivar."),
    ("Suspendida", "Decisión de NautilusTech, con motivo. Solo lectura. Un pago no la levanta."),
    ("Cancelada", "Fin del contrato. Nunca hay borrado inmediato."),
]
parts.append('</main>')
parts.append('<h2 id="comercial">9. Modelo comercial (Sprint 05)</h2><p>Capturas reales con datos ficticios. Solo el superadministrador de NautilusTech maneja precios, descuentos, cobros y pagos; el soporte no ve montos. Los precios están configurados, pero no cerrados.</p><dl>')
for t, d in ESTADOS:
    parts.append(f'<dt><strong>{esc(t)}</strong></dt><dd>{esc(d)}</dd>')
parts.append('</dl><main>')
for f, cap, helps in S5:
    parts.append(f'<section class="wide"><h3>{esc(cap)}</h3><img src="sprint-05/evidencias/{f}" alt="{esc(cap)}" loading="lazy" style="width:100%;border-radius:12px;border:1px solid var(--bd)"><dl class="jz-help">')
    for t, d in helps:
        parts.append(f'<dt>{esc(t)} {help_btn(t, d)}</dt><dd>{esc(d)}</dd>')
    parts.append('</dl></section>')
S6 = [
    ("panel-dashboard-light.png", "Dashboard operativo y financiero (tema claro)", [
        ("Ingreso", "Tarifas de los servicios finalizados en el periodo. No es dinero recibido."),
        ("Costo", "Gastos aprobados con fecha en el periodo. Los anticipos no son costo."),
        ("Margen", "Ingreso menos costo. Es estimado: no incluye mantenimiento programado, depreciación ni nómina."),
        ("Margen %", "Margen dividido por el ingreso. Sin ingreso no se calcula.")]),
    ("panel-dashboard-dark.png", "Dashboard en tema oscuro", [
        ("Gráfico por mes", "Pasa el cursor, toca o usa Tab sobre un mes. También puedes verlo como tabla.")]),
    ("panel-dashboard-movil.png", "Dashboard en celular", [
        ("Periodo", "Elige desde y hasta. Por defecto, el mes en curso; máximo un año.")]),
    ("panel-reportes.png", "Reportes disponibles", [
        ("Reportes avanzados", "Clientes, rutas y comparativo, desde el plan Profesional.")]),
    ("panel-reporte-vehiculos.png", "Rentabilidad por vehículo, con conciliación y exportación", [
        ("Conciliación", "Explica por qué el costo por viaje y por vehículo pueden ser distintos. Cuadra peso a peso."),
        ("Exportar", "Descarga todas las filas con los filtros actuales. Queda en la auditoría.")]),
    ("panel-reporte-viajes.png", "Rentabilidad por viaje", [
        ("Gastos repartidos", "Parte de los gastos del vehículo que no son de un servicio. Se reparten por km o por viaje, según Ajustes.")]),
    ("panel-reporte-clientes.png", "Rentabilidad por cliente", [("Por cliente", "Viajes terminados agrupados por cliente.")]),
    ("panel-reporte-comparativo.png", "Comparativo con el periodo anterior", [("Periodo anterior", "El inmediatamente anterior, de igual duración.")]),
    ("panel-reportes-esencial.png", "Reportes en el plan Esencial", [("Candado", "Reporte de un plan superior; la ayuda dice cuál lo habilita.")]),
]
parts.append('</main>')
parts.append('<h2 id="reportes">10. Dashboard y reportes (Sprint 06)</h2><p>Capturas reales con datos ficticios. El despachador ve la operación sin dinero; el Administrador ve el margen solo si el Dueño lo activa en Ajustes. Todo sigue disponible con la cuenta vencida o suspendida.</p><main>')
for f, cap, helps in S6:
    w = "max-width:390px" if "movil" in f else "width:100%"
    parts.append(f'<section class="wide"><h3>{esc(cap)}</h3><img src="sprint-06/evidencias/{f}" alt="{esc(cap)}" loading="lazy" style="{w};border-radius:12px;border:1px solid var(--bd)"><dl class="jz-help">')
    for t, d in helps:
        parts.append(f'<dt>{esc(t)} {help_btn(t, d)}</dt><dd>{esc(d)}</dd>')
    parts.append('</dl></section>')
S7 = [
    ("panel-mapa-light.png", "Mapa en vivo (tema claro)", [
        ("Colores", "Verde: menos de 90 segundos. Naranja: hasta 5 minutos. Gris: sin señal."),
        ("En vivo", "Las posiciones llegan solas. Si se corta, se actualiza cada 20 segundos.")]),
    ("panel-mapa-vehiculo-light.png", "Detalle de un vehículo", [("Precisión", "Margen de error del GPS del celular, en metros.")]),
    ("panel-mapa-dark.png", "Mapa en tema oscuro", [("Lista", "Toca un vehículo para centrarlo. Funciona aunque el fondo del mapa no cargue.")]),
    ("panel-mapa-movil.png", "Mapa en celular", [("Acercar", "Usa + y −, o pellizca el mapa.")]),
    ("panel-historial.png", "Historial de recorridos", [
        ("Distancia GPS", "Estimada. La lectura oficial es el odómetro."),
        ("Vacíos", "Veces que pasaron más de 5 minutos sin posiciones durante un viaje.")]),
    ("panel-geocercas.png", "Geocercas", [
        ("Radio", "Mínimo 50 metros. Con menos de 100 puede haber avisos falsos."),
        ("Límite de velocidad", "Dentro de la zona se usa el menor entre este y el de la empresa.")]),
    ("panel-alertas.png", "Alertas de velocidad y geocercas", [("Alertas", "Informativas. No son sanciones.")]),
    ("app-consentimiento.png", "App: consentimiento antes de activar la ubicación", [("Aceptar y activar", "Tu empresa te ve solo durante el servicio.")]),
    ("app-activa.png", "App: ubicación activa", [("Ubicación activa", "Se apaga sola al finalizar el servicio.")]),
    ("app-notificacion.png", "App: notificación mientras está activa", [("Notificación", "Siempre visible mientras se captura la ubicación.")]),
    ("app-pendientes.png", "App: posiciones guardadas sin conexión", [("Posiciones por enviar", "Se envían solas al volver la señal.")]),
]
import os
parts.append('</main>')
parts.append('<h2 id="rastreo">11. Mapa y ubicación (Sprint 07)</h2><p>Capturas reales con recorridos ficticios. Desde el plan Profesional. La ubicación se captura solo durante un servicio en curso, con consentimiento del conductor. No es un rastreador antirrobo.</p><main>')
for f, cap, helps in S7:
    if not os.path.exists(os.path.join(os.path.dirname(OUT) or ".", "sprint-07", "evidencias", f)):
        raise SystemExit("Falta la captura " + f)
    w = "max-width:390px" if ("movil" in f or f.startswith("app-")) else "width:100%"
    parts.append(f'<section class="wide"><h3>{esc(cap)}</h3><img src="sprint-07/evidencias/{f}" alt="{esc(cap)}" loading="lazy" style="{w};border-radius:12px;border:1px solid var(--bd)"><dl class="jz-help">')
    for t, d in helps:
        parts.append(f'<dt>{esc(t)} {help_btn(t, d)}</dt><dd>{esc(d)}</dd>')
    parts.append('</dl></section>')
S8 = [
    ("panel-documentos-light.png", "Documentos y vencimientos (tema claro)", [
        ("Requieren atención", "Vencidos y por vencer, del más urgente al menos. Los días de aviso se cambian en Ajustes."),
        ("Renovar", "Registra uno del mismo tipo: el anterior se conserva."),
        ("Anular", "Para corregir un error, con motivo. Vuelve el anterior.")]),
    ("panel-documentos-dark.png", "Documentos en tema oscuro", [("Vigencia legal", "El aviso usa la fecha que escribes. No consulta al RUNT.")]),
    ("panel-documentos-movil.png", "Documentos en celular", [("Archivo", "Opcional: foto o PDF de hasta 10 MB.")]),
    ("panel-mantenimiento-light.png", "Planes y órdenes de mantenimiento (tema claro)", [
        ("Próximo", "Kilómetros o fecha: cuenta lo que ocurra primero."),
        ("Crear orden", "Al cerrarla, el plan empieza a contar de nuevo.")]),
    ("panel-mantenimiento-dark.png", "Mantenimiento en tema oscuro", [("Deja el vehículo en taller", "No se puede asignar hasta cerrar la orden. Sigue ocupando licencia.")]),
    ("panel-orden.png", "Orden en curso", [
        ("Costo", "Informativo. No suma al margen: registra la factura como gasto."),
        ("Servicios asignados", "Avisa si el vehículo tenía servicios pendientes.")]),
    ("panel-incidentes.png", "Incidentes", [("Gravedad", "Crítica: impide seguir o hay riesgo para personas.")]),
    ("panel-incidente.png", "Seguimiento de un incidente", [("Qué se hizo", "Obligatorio. Cada gestión queda en el historial.")]),
    ("app-documentos.png", "App: documentos del conductor y de su vehículo", [("Documentos", "Se ven sin conexión. Los registra la empresa.")]),
    ("app-mas.png", "App: documentos y botón de emergencia", [("Emergencia", "Abre el marcador. La llamada la haces tú; FleetFlow no despacha ayuda.")]),
    ("app-novedad-foto.png", "App: reportar una novedad con fotos", [("Fotos", "Hasta cinco. Se suben solas cuando haya señal.")]),
    ("panel-incidente-foto.png", "Panel: la foto que llegó desde la app", [("Fotos", "Solo las ven quien reportó y quienes gestionan.")]),
]
parts.append('</main>')
parts.append('<h2 id="cuidado">12. Documentos, mantenimiento e incidentes (Sprint 08)</h2><p>Capturas reales con datos ficticios. Incluidos en todos los planes. Con la cuenta vencida o suspendida se consultan, sin cambios.</p><main>')
for f, cap, helps in S8:
    if not os.path.exists(os.path.join(os.path.dirname(OUT) or ".", "sprint-08", "evidencias", f)):
        raise SystemExit("Falta la captura " + f)
    w = "max-width:390px" if ("movil" in f or f.startswith("app-")) else "width:100%"
    parts.append(f'<section class="wide"><h3>{esc(cap)}</h3><img src="sprint-08/evidencias/{f}" alt="{esc(cap)}" loading="lazy" style="{w};border-radius:12px;border:1px solid var(--bd)"><dl class="jz-help">')
    for t, d in helps:
        parts.append(f'<dt>{esc(t)} {help_btn(t, d)}</dt><dd>{esc(d)}</dd>')
    parts.append('</dl></section>')
S9 = [
    ("app-gastos.png", "App: registrar a mano, por voz o con la factura", [("Gasto por voz y Leer factura", "Con el plan Inteligente AI. Registrar a mano siempre está disponible.")]),
    ("app-consentimiento.png", "App: consentimiento antes del primer uso", [("Aceptar", "Explica qué se envía y cuándo se borra.")]),
    ("app-borrador.png", "App: propuesta lista para revisar", [("Revisar", "Nada se guarda hasta que tú confirmes.")]),
    ("app-revisar.png", "App: revisar la propuesta", [("Revisa antes de guardar", "Corrige lo que haga falta. Lo que no se encontró llega vacío.")]),
    ("app-voz.png", "App: gasto por voz", [("Vehículo detenido", "Úsalo solo estacionado.")]),
    ("app-grabando.png", "App: grabando", [("Terminar", "Se detiene sola a los 60 segundos o al salir de la app.")]),
    ("app-cola.png", "App: grabación en cola", [("Se enviará cuando haya señal", "Se guarda en el teléfono.")]),
    ("app-no-se-entendio.png", "App: no se entendió", [("Registrar a mano", "No consume cuota.")]),
    ("consola-empresa-administradores.png", "Consola: administradores de una empresa", [("Asociar administrador", "Solo el superadministrador. Muestra cuentas y roles, nunca datos operativos.")]),
    ("consola-asociar-administrador.png", "Consola: asociar un Dueño o un Administrador", [("Rol en la empresa", "Dueño: control total de su empresa. Administrador: operación y usuarios."), ("Enlace", "De un solo uso; vence en 72 horas. En desarrollo se muestra en pantalla porque no hay correo.")]),
]
parts.append('</main>')
parts.append('<h2 id="ia">13. Gasto por voz y lectura de facturas (Sprint 09)</h2><p>Capturas reales con datos ficticios. Plan Inteligente AI. La IA propone y el conductor confirma; si un dato es dudoso, queda vacío.</p><main>')
for f, cap, helps in S9:
    if not os.path.exists(os.path.join(os.path.dirname(OUT) or ".", "sprint-09", "evidencias", f)):
        raise SystemExit("Falta la captura " + f)
    parts.append(f'<section class="wide"><h3>{esc(cap)}</h3><img src="sprint-09/evidencias/{f}" alt="{esc(cap)}" loading="lazy" style="{"max-width:390px" if f.startswith("app-") else "width:100%"};border-radius:12px;border:1px solid var(--bd)"><dl class="jz-help">')
    for t, d in helps:
        parts.append(f'<dt>{esc(t)} {help_btn(t, d)}</dt><dd>{esc(d)}</dd>')
    parts.append('</dl></section>')
parts.append('</main></body></html>')
open(OUT,"w",encoding="utf-8").write("".join(parts))
print("ok", uid[0], "ayudas")
