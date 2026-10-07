"""API routes, mounted under /api/."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from apps.ongs.views import (
    AvailabilityView,
    CertificationListView,
    LoginView,
    ONGViewSet,
    RegisterView,
    TokenView,
)

router = DefaultRouter()
router.register(r"ongs", ONGViewSet, basename="ong")

urlpatterns = [
    path("auth/login/", LoginView.as_view(), name="login"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="refresh"),
    path("auth/token/", TokenView.as_view(), name="token"),
    path("ongs/register/", RegisterView.as_view(), name="ong-register"),
    path("certifications/", CertificationListView.as_view(), name="certification-list"),
    path("resources/availability/", AvailabilityView.as_view(), name="availability"),
    path("", include(router.urls)),
]
