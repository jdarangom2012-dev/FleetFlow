from django.urls import path

from . import finance_views, fleet_views, map_views, report_views, views

app_name = "panel"

urlpatterns = [
    path("ingresar/", views.login_view, name="login"),
    path("verificar/", views.mfa_verify, name="mfa-verify"),
    path("salir/", views.logout_view, name="logout"),
    path("empresa/", views.select_tenant, name="select-tenant"),
    path("", report_views.dashboard, name="dashboard"),
    path("suscripcion/", views.subscription, name="subscription"),
    path("usuarios/", views.users, name="users"),
    path("usuarios/invitaciones/<uuid:pk>/revocar/", views.revoke_invitation, name="revoke-invitation"),
    path("soporte/", views.support_access, name="support-access"),
    path("soporte/<uuid:pk>/revocar/", views.revoke_support_access, name="revoke-support-access"),
    path("ajustes/", views.settings_view, name="settings"),
    path("dispositivos/", views.devices, name="devices"),
    path("vehiculos/", fleet_views.vehicles, name="vehicles"),
    path("vehiculos/<uuid:pk>/estado/", fleet_views.vehicle_status, name="vehicle-status"),
    path("conductores/", fleet_views.drivers, name="drivers"),
    path("clientes/", fleet_views.customers, name="customers"),
    path("servicios/", fleet_views.services_list, name="services"),
    path("servicios/<uuid:pk>/", fleet_views.service_detail, name="service-detail"),
    path("inspecciones/", fleet_views.inspections_list, name="inspections"),
    path("gastos/", finance_views.expenses_list, name="expenses"),
    path("gastos/comprobantes/<uuid:pk>/", finance_views.attachment_view, name="attachment"),
    path("anticipos/", finance_views.advances, name="advances"),
    path("liquidaciones/", finance_views.settlements, name="settlements"),
    path("liquidaciones/<uuid:pk>/", finance_views.settlement_detail, name="settlement-detail"),
    path("mapa/", map_views.live, name="map"),
    path("mapa/posiciones/", map_views.positions, name="map-positions"),
    path("mapa/ticket/", map_views.ticket, name="map-ticket"),
    path("mapa/historial/", map_views.history, name="map-history"),
    path("mapa/alertas/", map_views.alerts, name="map-alerts"),
    path("geocercas/", map_views.geofences, name="geofences"),
    path("reportes/", report_views.reports_index, name="reports"),
    path("reportes/<slug:code>/", report_views.report, name="report"),
    path("seguridad/mfa/", views.mfa_setup, name="mfa-setup"),
    path("invitacion/<str:token>/", views.accept_invitation, name="accept-invitation"),
    path("tema/", views.set_theme, name="theme"),
]
