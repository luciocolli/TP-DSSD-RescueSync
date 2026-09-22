"""API-only URLs (DRF) — consumed by Bonita and by the SPA later."""

from django.urls import include, path
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from apps.bonita.views import OffersByEmergencyView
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
    path("", include(router.urls)),
]
