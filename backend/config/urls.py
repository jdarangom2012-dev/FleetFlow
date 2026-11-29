from django.conf import settings
from django.urls import include, path
from django.views.generic import RedirectView

from apps.core.views import health_live, health_ready
from apps.platform_admin.site import site as platform_site

urlpatterns = [
    path(settings.ADMIN_URL, platform_site.urls),
    path("app/", include("apps.panel.urls")),
    path("api/v1/", include("apps.api.urls")),
    path("health/live", health_live, name="health-live"),
    path("health/ready", health_ready, name="health-ready"),
    path("", RedirectView.as_view(pattern_name="panel:login", permanent=False)),
]
