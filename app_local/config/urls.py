"""Root URL config — RescueSync local app."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", RedirectView.as_view(url="/dashboard/", permanent=False), name="home"),
    path("accounts/", include("apps.accounts.urls", namespace="accounts")),
    path("geo/", include("apps.geo.urls", namespace="geo")),
    path("emergencies/", include("apps.emergencies.urls", namespace="emergencies")),
    path("offers/", include("apps.offers.urls", namespace="offers")),
    path("organizations/", include("apps.organizations.urls", namespace="organizations")),
    path("bonita/", include("apps.bonita.urls", namespace="bonita")),
    path("dashboard/", include("apps.dashboard.urls", namespace="dashboard")),
    path("api/", include("config.api_urls", namespace="api")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.BASE_DIR / "static")
