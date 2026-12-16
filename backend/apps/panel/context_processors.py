from apps.accounts.permissions import can

NAV = [
    (
        "Operación",
        [
            ("Dashboard", "panel:dashboard", None, None, "Resumen de tu empresa."),
            ("Servicios", "panel:services", "services.view", "CORE", "Crea, programa y asigna servicios."),
            ("Vehículos", "panel:vehicles", "fleet.view", "CORE", "Cada vehículo activo o en taller ocupa una licencia."),
            ("Conductores", "panel:drivers", "fleet.view", "CORE", "Personas que conducen y su licencia."),
            ("Clientes", "panel:customers", "fleet.view", "CORE", "Quienes solicitan servicios."),
            ("Inspecciones", "panel:inspections", "inspection.view", "INSPECTIONS", "Hallazgos críticos que impiden salir."),
            ("Documentos", "panel:documents", "documents.view", "DOCUMENTS", "SOAT, técnico-mecánica, licencias y sus vencimientos."),
            ("Mantenimiento", "panel:maintenance", "maintenance.view", "MAINTENANCE", "Planes por km o fecha y órdenes de trabajo."),
            ("Incidentes", "panel:incidents", "incident.view_all", "CORE", "Novedades reportadas en ruta y su seguimiento."),
            ("Mapa", "panel:map", "tracking.view", "GPS", "Última posición de los vehículos en servicio."),
            ("Historial", "panel:map-history", "tracking.view", "GPS", "Recorrido de un vehículo en un día."),
            ("Geocercas", "panel:geofences", "tracking.view", "GEOFENCES", "Zonas con avisos de entrada y salida."),
            ("Alertas", "panel:map-alerts", "tracking.view", "GEOFENCES", "Velocidad y entradas o salidas de zonas."),
        ],
    ),
    (
        "Finanzas",
        [
            ("Gastos", "panel:expenses", "expenses.view_all", "CORE", "Revisa, aprueba o rechaza los gastos."),
            (
                "Base",
                "panel:advances",
                "advances.view_all",
                "SETTLEMENTS",
                "Plata entregada a conductores para peajes y gastos (no es costo).",
            ),
            (
                "Liquidaciones",
                "panel:settlements",
                "settlements.view_all",
                "SETTLEMENTS",
                "Base entregada menos gastos aprobados por conductor y periodo.",
            ),
            ("Reportes", "panel:reports", "reports.dashboard", "REPORTS", "Rentabilidad, gastos y servicios, con exportación a Excel."),
        ],
    ),
    (
        "Cuenta",
        [
            (
                "Suscripción y licencias",
                "panel:subscription",
                "subscription.view",
                None,
                "Plan, módulos, licencias usadas y vigencia. Solo lectura.",
            ),
            ("Usuarios", "panel:users", "users.view", None, "Invita personas y asigna roles."),
            (
                "Dispositivos",
                "panel:devices",
                "devices.view",
                None,
                "Teléfonos de tu equipo y su último estado de sincronización reportado.",
            ),
            (
                "Acceso de soporte",
                "panel:support-access",
                "support_access.view",
                None,
                "Permiso temporal de solo lectura para NautilusTech.",
            ),
            ("Ajustes", "panel:settings", None, None, "Configuración operativa de la empresa."),
        ],
    ),
]


def _first_plan(module: str) -> str:
    """Nombre del primer plan que habilita el módulo (para explicar el candado)."""
    from apps.licensing.services import plans_with

    plans = plans_with(module)
    return plans[0].name if plans else ""


def panel(request):
    roles = getattr(request, "roles", set())
    ent = getattr(request, "entitlements", None)
    modules = set(ent.modules) if ent else set()
    nav = []
    for group, items in NAV:
        entries = []
        for label, url, action, module, help_text in items:
            if action and not can(roles, action):
                continue
            locked = ""
            if module and module not in modules:
                if ent is None:
                    continue
                locked = _first_plan(module)
                if not locked:
                    continue
            entries.append({"label": label, "url": url, "help": help_text, "soon": url is None, "locked": locked})
        if entries:
            nav.append({"group": group, "items": entries})
    theme = request.COOKIES.get("ff_theme", "auto")
    return {
        "ff_nav": nav,
        "ff_theme": theme if theme in ("light", "dark", "auto") else "auto",
        "ff_entitlements": ent,
        "ff_roles": roles,
        "ff_actions": {a for a in ("billing.view",) if can(roles, a)},
    }
