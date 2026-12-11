"""Root URL configuration for FotoZin API and admin."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from common.views import HealthCheckView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health/", HealthCheckView.as_view(), name="health-check"),
    path("api/accounts/", include("accounts.urls")),
    path("api/studios/", include("accounts.studio_urls")),
    path("api/events/", include("events.urls")),
    path("api/subscriptions/", include("subscriptions.urls")),
    path("api/analytics/", include("analytics.urls")),
    path("api/", include("ai_processing.urls")),
    path("api/", include("galleries.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
