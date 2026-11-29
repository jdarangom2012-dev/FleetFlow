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
            ("Mapa", None, None, "GPS", "Disponible en el Sprint 06 (plan Profesional)."),
        ],
    ),
    (
        "Finanzas",
        [
            ("Gastos", "panel:expenses", "expenses.view_all", "CORE", "Revisa, aprueba o rechaza los gastos."),
            ("Anticipos", "panel:advances", "advances.view_all", "CORE", "Dinero entregado a conductores (no es costo)."),
            (
                "Liquidaciones",
                "panel:settlements",
                "settlements.view_all",
                "CORE",
                "Anticipos menos gastos aprobados por conductor y periodo.",
            ),
            ("Reportes", None, None, "REPORTS", "Disponible en el Sprint 05."),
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
            if module and module not in modules:
                continue
            entries.append({"label": label, "url": url, "help": help_text, "soon": url is None})
        if entries:
            nav.append({"group": group, "items": entries})
    theme = request.COOKIES.get("ff_theme", "auto")
    return {"ff_nav": nav, "ff_theme": theme if theme in ("light", "dark", "auto") else "auto", "ff_entitlements": ent, "ff_roles": roles}
