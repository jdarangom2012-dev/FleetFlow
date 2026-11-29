from django.urls import path
from drf_spectacular.views import SpectacularAPIView

from . import auth_views, sync_views, views

app_name = "api"

urlpatterns = [
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    # Autenticación (no existe /auth/register ni /signup: el alta es solo por invitación)
    path("auth/login", auth_views.LoginView.as_view(), name="login"),
    path("auth/mfa/verify", auth_views.MfaVerifyView.as_view(), name="mfa-verify"),
    path("auth/refresh", auth_views.RefreshView.as_view(), name="refresh"),
    path("auth/logout", auth_views.LogoutView.as_view(), name="logout"),
    path("auth/invitations/<str:token>", auth_views.InvitationView.as_view(), name="invitation"),
    path("auth/invitations/<str:token>/accept", auth_views.InvitationView.as_view(), name="invitation-accept"),
    path("me", views.MeView.as_view(), name="me"),
    path("me/tenants", views.MyTenantsView.as_view(), name="me-tenants"),
    # Empresa activa (encabezado X-Tenant-ID)
    path("tenant", views.TenantView.as_view(), name="tenant"),
    path("tenant/settings", views.TenantSettingsView.as_view(), name="tenant-settings"),
    path("tenant/subscription", views.SubscriptionView.as_view(), name="tenant-subscription"),
    path("tenant/subscription/change-requests", views.SubscriptionChangeRequestView.as_view(), name="subscription-change-request"),
    path("memberships", views.MembershipListView.as_view(), name="memberships"),
    path("memberships/<uuid:pk>", views.MembershipDetailView.as_view(), name="membership"),
    path("invitations", views.InvitationListView.as_view(), name="invitations"),
    path("invitations/<uuid:pk>/revoke", views.InvitationRevokeView.as_view(), name="invitation-revoke"),
    path("support-access", views.SupportAccessView.as_view(), name="support-access"),
    path("support-access/<uuid:pk>/revoke", views.SupportAccessRevokeView.as_view(), name="support-access-revoke"),
    path("audit", views.AuditListView.as_view(), name="audit"),
    # Dispositivos y sincronización offline-first
    path("devices/register", sync_views.DeviceRegisterView.as_view(), name="device-register"),
    path("devices", sync_views.DeviceListView.as_view(), name="devices"),
    path("devices/<uuid:pk>/revoke", sync_views.DeviceRevokeView.as_view(), name="device-revoke"),
    path("sync/push", sync_views.SyncPushView.as_view(), name="sync-push"),
    path("sync/results", sync_views.SyncResultsView.as_view(), name="sync-results"),
    path("sync/pull", sync_views.SyncPullView.as_view(), name="sync-pull"),
    path("sync/bootstrap", sync_views.SyncBootstrapView.as_view(), name="sync-bootstrap"),
]
