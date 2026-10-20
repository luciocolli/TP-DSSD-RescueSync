from django.contrib.auth import authenticate
from django.db.models import F, Q, Sum
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    inline_serializer,
)
from rest_framework import generics, permissions, serializers, status, viewsets
from rest_framework.parsers import FormParser
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.settings import api_settings as jwt_settings
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.views import TokenObtainPairView

from .models import ONG, Certification, Resource
from .permissions import SYSTEM_GROUP, is_system
from .serializers import (
    CertificationSerializer,
    ONGDetailSerializer,
    ONGSerializer,
    RegisterSerializer,
)


def _truthy(value: str | None) -> bool:
    return (value or "").lower() in {"1", "true", "yes"}


class TokenView(APIView):
    """OAuth2 client-credentials grant. `client_id`/`client_secret` are a `system` user's login."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    parser_classes = [FormParser]  # RFC 6749 token requests are form-encoded
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(
        tags=["auth"],
        summary="OAuth2 client-credentials token",
        request={
            "application/x-www-form-urlencoded": inline_serializer(
                "TokenRequest",
                {
                    "grant_type": serializers.CharField(help_text="Must be client_credentials."),
                    "client_id": serializers.CharField(),
                    "client_secret": serializers.CharField(),
                },
            )
        },
        responses={
            200: inline_serializer(
                "TokenResponse",
                {
                    "access_token": serializers.CharField(),
                    "token_type": serializers.CharField(),
                    "expires_in": serializers.IntegerField(help_text="Seconds."),
                },
            ),
            400: inline_serializer("TokenUnsupported", {"error": serializers.CharField()}),
            401: inline_serializer("TokenInvalidClient", {"error": serializers.CharField()}),
        },
    )
    def post(self, request):
        if request.data.get("grant_type") != "client_credentials":
            return Response({"error": "unsupported_grant_type"}, status=status.HTTP_400_BAD_REQUEST)
        user = authenticate(
            request,
            username=request.data.get("client_id", ""),
            password=request.data.get("client_secret", ""),
        )
        if user is None or not user.groups.filter(name=SYSTEM_GROUP).exists():
            return Response({"error": "invalid_client"}, status=status.HTTP_401_UNAUTHORIZED)
        access = AccessToken.for_user(user)
        return Response(
            {
                "access_token": str(access),
                "token_type": "Bearer",
                "expires_in": int(jwt_settings.ACCESS_TOKEN_LIFETIME.total_seconds()),
            }
        )


class LoginView(TokenObtainPairView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class RegisterView(generics.CreateAPIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AnonRateThrottle]
    serializer_class = RegisterSerializer

    @extend_schema(
        tags=["onboarding"],
        summary="Register an ONG",
        description=(
            "Creates a user and a disabled ONG with its declared certifications and resources. "
            "A national administrator enables the ONG from the admin."
        ),
        responses={201: ONGSerializer},
    )
    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ong = serializer.save()
        return Response(ONGSerializer(ong).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["catalog"])
class ONGViewSet(viewsets.ReadOnlyModelViewSet):
    lookup_field = "tax_id"
    lookup_value_regex = "[^/]+"

    def get_queryset(self):
        qs = ONG.objects.prefetch_related("certifications", "resources")
        
        # Si no es usuario del sistema, forzamos siempre a que solo vea las habilitadas
        if not is_system(self.request.user):
            return qs.filter(is_enabled=True)
            
        # Si es usuario del sistema, evaluamos si mandó el parámetro explícitamente
        enabled_param = self.request.query_params.get("enabled")
        if enabled_param is not None:
            qs = qs.filter(is_enabled=_truthy(enabled_param))
            
        return qs

    def get_serializer_class(self):
        return ONGDetailSerializer if self.action == "retrieve" else ONGSerializer

    @extend_schema(
        parameters=[OpenApiParameter("enabled", OpenApiTypes.BOOL, description="Only enabled.")]
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)


@extend_schema(
    tags=["catalog"],
    parameters=[
        OpenApiParameter("ong", OpenApiTypes.STR, description="ONG tax id."),
        OpenApiParameter("resource_type", OpenApiTypes.STR),
        OpenApiParameter("valid", OpenApiTypes.BOOL, description="Only currently valid."),
    ],
)
class CertificationListView(generics.ListAPIView):
    serializer_class = CertificationSerializer

    def get_queryset(self):
        params = self.request.query_params
        qs = Certification.objects.select_related("ong")
        if not is_system(self.request.user):
            qs = qs.filter(ong__is_enabled=True)
        if params.get("ong"):
            qs = qs.filter(ong__tax_id=params["ong"])
        if params.get("resource_type"):
            qs = qs.filter(resource_type=params["resource_type"])

        valid_param = params.get("valid")
        if valid_param is not None:
            if _truthy(valid_param):
                # valid=true: Trae las que no vencen nunca o las que vencen hoy o en el futuro
                qs = qs.filter(Q(valid_until__isnull=True) | Q(valid_until__gte=timezone.localdate()))
            else:
                # valid=false: Trae las que tienen fecha de vencimiento y ya pasaron
                qs = qs.filter(valid_until__isnull=False, valid_until__lt=timezone.localdate())
        return qs


class AvailabilityView(APIView):
    @extend_schema(
        tags=["catalog"],
        summary="Global availability by resource type",
        description="Counts only enabled ONGs.",
        parameters=[OpenApiParameter("resource_type", OpenApiTypes.STR)],
        responses=OpenApiResponse(
            response=inline_serializer(
                "Availability",
                {
                    "resource_type": serializers.CharField(),
                    "total_quantity": serializers.IntegerField(),
                    "committed_quantity": serializers.IntegerField(),
                    "available": serializers.IntegerField(),
                },
                many=True,
            )
        ),
    )
    def get(self, request):
        qs = Resource.objects.filter(ong__is_enabled=True)
        if request.query_params.get("resource_type"):
            qs = qs.filter(resource_type=request.query_params["resource_type"])
        rows = (
            qs.values("resource_type")
            .annotate(total=Sum("total_quantity"), committed=Sum("committed_quantity"))
            .annotate(available=F("total") - F("committed"))
            .order_by("resource_type")
        )
        return Response(
            [
                {
                    "resource_type": r["resource_type"],
                    "total_quantity": r["total"],
                    "committed_quantity": r["committed"],
                    "available": r["available"],
                }
                for r in rows
            ]
        )
