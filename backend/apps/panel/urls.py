from django.urls import path

from . import views

app_name = "panel"

urlpatterns = [
    path("ingresar/", views.login_view, name="login"),
    path("verificar/", views.mfa_verify, name="mfa-verify"),
    path("salir/", views.logout_view, name="logout"),
    path("empresa/", views.select_tenant, name="select-tenant"),
    path("", views.dashboard, name="dashboard"),
    path("suscripcion/", views.subscription, name="subscription"),
    path("usuarios/", views.users, name="users"),
    path("usuarios/invitaciones/<uuid:pk>/revocar/", views.revoke_invitation, name="revoke-invitation"),
    path("soporte/", views.support_access, name="support-access"),
    path("soporte/<uuid:pk>/revocar/", views.revoke_support_access, name="revoke-support-access"),
    path("ajustes/", views.settings_view, name="settings"),
    path("dispositivos/", views.devices, name="devices"),
    path("seguridad/mfa/", views.mfa_setup, name="mfa-setup"),
    path("invitacion/<str:token>/", views.accept_invitation, name="accept-invitation"),
    path("tema/", views.set_theme, name="theme"),
]
