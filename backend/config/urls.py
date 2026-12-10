from django.conf import settings
from django.urls import include, path
from django.views.generic import RedirectView

from apps.core.views import health_live, health_ready, legal_account_deletion, legal_privacy
from apps.platform_admin.site import site as platform_site

urlpatterns = [
    path(settings.ADMIN_URL, platform_site.urls),
    path("app/", include("apps.panel.urls")),
    path("api/v1/", include("apps.api.urls")),
    path("health/live", health_live, name="health-live"),
    path("health/ready", health_ready, name="health-ready"),
    path("privacidad/", legal_privacy, name="legal-privacy"),
    path("eliminar-cuenta/", legal_account_deletion, name="legal-account-deletion"),
    path("", RedirectView.as_view(pattern_name="panel:login", permanent=False)),
]
