"""API-only URLs (DRF) — consumed by Bonita and by the SPA later."""

from django.conf import settings
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from apps.bonita.views import (
    CommitmentResultView,
    OffersByEmergencyView,
    ValidationResultView,
)
from apps.emergencies.api import EmergencyViewSet
from apps.offers.api import OfferViewSet

app_name = "api"

router = DefaultRouter()
router.register(r"emergencies", EmergencyViewSet, basename="emergency")
router.register(r"offers", OfferViewSet, basename="offer")

urlpatterns = [
    path("auth/token/", obtain_auth_token, name="obtain-token"),
    # Bonita calls this when its timer expires
    path(
        "emergencies/<int:emergency_id>/offers/",
        OffersByEmergencyView.as_view(),
        name="bonita-emergency-offers",
    ),
    # Bonita reports the national validation result here
    path(
        "emergencies/<int:emergency_id>/validation/",
        ValidationResultView.as_view(),
        name="bonita-emergency-validation",
    ),
    # Bonita reports the national commitment result here
    path(
        "emergencies/<int:emergency_id>/commitment/",
        CommitmentResultView.as_view(),
        name="bonita-emergency-commitment",
    ),
    path("", include(router.urls)),
]

if settings.DEBUG:
    urlpatterns += [
        path("schema/", SpectacularAPIView.as_view(), name="schema"),
        path(
            "docs/",
            SpectacularSwaggerView.as_view(url_name="api:schema"),
            name="swagger-ui",
        ),
        path(
            "redoc/",
            SpectacularRedocView.as_view(url_name="api:schema"),
            name="redoc",
        ),
    ]
