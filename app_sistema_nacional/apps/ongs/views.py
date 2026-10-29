from django.contrib.auth import authenticate
from django.db.models import F, Q, Sum
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
    inline_serializer,
)
from rest_framework import generics, permissions, serializers, status, viewsets
from rest_framework.parsers import FormParser
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.settings import api_settings as jwt_settings
from rest_framework_simplejwt.tokens import AccessToken
from rest_framework_simplejwt.views import TokenViewBase

from .models import ONG, Certification, Resource
from .permissions import SYSTEM_GROUP, is_system
from .serializers import (
    CertificationSerializer,
    LoginSerializer,
    ONGDetailSerializer,
    ONGSerializer,
    RegisterSerializer,
)


def _parse_bool(value: str | None) -> bool | None:
    """True/False for an explicit boolean query param; None (no filter) if missing or unknown."""
    value = (value or "").lower()
    if value in {"1", "true", "yes"}:
        return True
    if value in {"0", "false", "no"}:
        return False
    return None


class TokenView(APIView):
    """OAuth2 client-credentials grant. `client_id`/`client_secret` are a `system` user's login."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    parser_classes = [FormParser]  # RFC 6749 token requests are form-encoded
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    @extend_schema(
        tags=["auth"],
        summary="Token OAuth2 (client credentials)",
        description=(
            "Grant OAuth2 client credentials. `client_id` y `client_secret` son el usuario y la "
            "contraseña de un cliente del grupo `system`, por ejemplo Bonita. El cuerpo va como "
            "form-urlencoded."
        ),
        request={
            "application/x-www-form-urlencoded": inline_serializer(
                "TokenRequest",
                {
                    "grant_type": serializers.CharField(help_text="Debe ser client_credentials."),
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
                    "expires_in": serializers.IntegerField(help_text="Segundos."),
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


# Explicit responses: by default the schema would reuse LoginSerializer, whose fields are write-only.
@extend_schema_view(
    post=extend_schema(
        tags=["auth"],
        summary="Login de administradores nacionales",
        description=(
            "Recibe usuario y contraseña de un superusuario (administrador nacional) y devuelve un "
            "token JWT `access`, sin `refresh`. Cualquier otra cuenta recibe el mismo 401 que unas "
            "credenciales inválidas. Bonita obtiene su token por `auth/token/`."
        ),
        responses={
            200: inline_serializer("LoginAccess", {"access": serializers.CharField()}),
            401: OpenApiResponse(
                response=inline_serializer("LoginInvalid", {"detail": serializers.CharField()}),
                description="Credenciales inválidas o la cuenta no es de un superusuario.",
            ),
        },
    )
)
class LoginView(TokenViewBase):
    serializer_class = LoginSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"


class RegisterView(generics.CreateAPIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = [AnonRateThrottle]
    serializer_class = RegisterSerializer

    @extend_schema(
        tags=["onboarding"],
        summary="Registrar una ONG",
        description=(
            "Crea una ONG deshabilitada con las certificaciones y los recursos declarados. No crea "
            "credenciales: las ONGs no se loguean en el sistema nacional. Un administrador "
            "nacional la habilita desde el admin."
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
        # Only system clients may see ONGs that are not enabled yet.
        if not is_system(self.request.user):
            return qs.filter(is_enabled=True)
        enabled = _parse_bool(self.request.query_params.get("enabled"))
        if enabled is not None:
            qs = qs.filter(is_enabled=enabled)
        return qs

    def get_serializer_class(self):
        return ONGDetailSerializer if self.action == "retrieve" else ONGSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "enabled",
                OpenApiTypes.BOOL,
                description=(
                    "Solo para clientes del sistema: true lista las ONGs habilitadas y false las "
                    "pendientes. El resto de los clientes ve siempre solo las habilitadas."
                ),
            )
        ]
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)


@extend_schema(
    tags=["catalog"],
    parameters=[
        OpenApiParameter("ong", OpenApiTypes.STR, description="CUIT de la ONG."),
        OpenApiParameter("resource_type", OpenApiTypes.STR),
        OpenApiParameter(
            "valid",
            OpenApiTypes.BOOL,
            description="true: solo las vigentes. false: solo las vencidas.",
        ),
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
        valid = _parse_bool(params.get("valid"))
        if valid is not None:
            # Same rule as Certification.is_valid: no end date, or not expired yet.
            current = Q(valid_until__isnull=True) | Q(valid_until__gte=timezone.localdate())
            qs = qs.filter(current) if valid else qs.exclude(current)
        return qs


class AvailabilityView(APIView):
    @extend_schema(
        tags=["catalog"],
        summary="Disponibilidad global por tipo de recurso",
        description="Solo cuenta las ONGs habilitadas.",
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
