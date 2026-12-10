from django.urls import path
from drf_spectacular.views import SpectacularAPIView

from . import ai_views, auth_views, care_views, expense_views, fleet_views, report_views, sync_views, tracking_views, views

app_name = "api"

urlpatterns = [
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    # Autenticación (no existe /auth/register ni /signup: el alta es solo por invitación)
    path("auth/login", auth_views.LoginView.as_view(), name="login"),
    path("auth/password/temporary", auth_views.TemporaryPasswordView.as_view(), name="password-temporary"),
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
    path("tracking/batch", tracking_views.BatchView.as_view(), name="tracking-batch"),
    path("tracking/latest", tracking_views.LatestView.as_view(), name="tracking-latest"),
    path("tracking/history", tracking_views.HistoryView.as_view(), name="tracking-history"),
    path("tracking/ws-ticket", tracking_views.TicketView.as_view(), name="tracking-ticket"),
    path("geofences", tracking_views.GeofencesView.as_view(), name="geofences"),
    path("dashboard", report_views.DashboardView.as_view(), name="dashboard"),
    path("reports/<slug:code>", report_views.ReportView.as_view(), name="report"),
    path("tenant/billing-periods", views.BillingPeriodsView.as_view(), name="tenant-billing-periods"),
    path("tenant/subscription/change-requests", views.SubscriptionChangeRequestView.as_view(), name="subscription-change-request"),
    path("memberships", views.MembershipListView.as_view(), name="memberships"),
    path("memberships/<uuid:pk>", views.MembershipDetailView.as_view(), name="membership"),
    path("invitations", views.InvitationListView.as_view(), name="invitations"),
    path("invitations/<uuid:pk>/revoke", views.InvitationRevokeView.as_view(), name="invitation-revoke"),
    path("support-access", views.SupportAccessView.as_view(), name="support-access"),
    path("support-access/<uuid:pk>/revoke", views.SupportAccessRevokeView.as_view(), name="support-access-revoke"),
    path("audit", views.AuditListView.as_view(), name="audit"),
    # Flota, servicios e inspecciones (Sprint 03)
    path("vehicles", fleet_views.VehicleListView.as_view(), name="vehicles"),
    path("vehicles/license-usage", fleet_views.LicenseUsageView.as_view(), name="license-usage"),
    path("vehicles/<uuid:pk>/status", fleet_views.VehicleStatusView.as_view(), name="vehicle-status"),
    path("drivers", fleet_views.DriverListView.as_view(), name="drivers"),
    path("customers", fleet_views.CustomerListView.as_view(), name="customers"),
    path("services", fleet_views.ServiceListView.as_view(), name="services"),
    path("services/<uuid:pk>/billing", fleet_views.ServiceBillingView.as_view(), name="service-billing"),
    path("services/<uuid:pk>/assign", fleet_views.ServiceAssignView.as_view(), name="service-assign"),
    path("services/<uuid:pk>/transition", fleet_views.ServiceTransitionView.as_view(), name="service-transition"),
    path("inspections/<uuid:pk>/resolve", fleet_views.InspectionResolveView.as_view(), name="inspection-resolve"),
    # Documentos, mantenimiento e incidentes (Sprint 08)
    path("documents", care_views.DocumentsView.as_view(), name="documents"),
    path("maintenance-plans", care_views.MaintenanceView.as_view(), name="maintenance-plans"),
    path("incidents/photos", care_views.IncidentPhotoUploadView.as_view(), name="incident-photo-upload"),
    path("incidents/photos/<uuid:pk>", care_views.IncidentPhotoView.as_view(), name="incident-photo"),
    # Voz y lectura de facturas (Sprint 09)
    path("ai/jobs", ai_views.JobsView.as_view(), name="ai-jobs"),
    path("ai/jobs/<uuid:pk>", ai_views.JobView.as_view(), name="ai-job"),
    path("ai/jobs/<uuid:pk>/discard", ai_views.JobDiscardView.as_view(), name="ai-job-discard"),
    # Comprobantes (Sprint 04)
    path("attachments", expense_views.AttachmentUploadView.as_view(), name="attachment-upload"),
    path("attachments/<uuid:pk>", expense_views.AttachmentDownloadView.as_view(), name="attachment-download"),
    # Dispositivos y sincronización offline-first
    path("devices/register", sync_views.DeviceRegisterView.as_view(), name="device-register"),
    path("devices", sync_views.DeviceListView.as_view(), name="devices"),
    path("devices/<uuid:pk>/revoke", sync_views.DeviceRevokeView.as_view(), name="device-revoke"),
    path("sync/push", sync_views.SyncPushView.as_view(), name="sync-push"),
    path("sync/results", sync_views.SyncResultsView.as_view(), name="sync-results"),
    path("sync/pull", sync_views.SyncPullView.as_view(), name="sync-pull"),
    path("sync/bootstrap", sync_views.SyncBootstrapView.as_view(), name="sync-bootstrap"),
]
