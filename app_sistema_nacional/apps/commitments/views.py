from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ongs.permissions import IsSystem

from . import services
from .serializers import ConsolidatedPayloadSerializer, ReleaseSerializer

Shortfalls = inline_serializer("Shortfalls", {"shortfalls": serializers.ListField()})


class ValidationView(APIView):
    permission_classes = [IsSystem]

    @extend_schema(
        tags=["validation"],
        summary="Validar ofertas contra las competencias de las ONGs",
        description=(
            "Sin estado. Nunca rechaza: cada oferta recibe una asignación (primary, support o "
            "not_enabled) con sus motivos en `reasons`, y `all_lots_covered` alimenta el gateway "
            "de Bonita."
        ),
        request=ConsolidatedPayloadSerializer,
        responses={200: dict},
    )
    def post(self, request):
        serializer = ConsolidatedPayloadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(services.validate_payload(serializer.validated_data))


class CommitView(APIView):
    permission_classes = [IsSystem]

    @extend_schema(
        tags=["commitments"],
        summary="Comprometer recursos de las ofertas adjudicadas",
        description=(
            "Atómico y de todo o nada, con bloqueos de fila de PostgreSQL. Idempotente por "
            "oferta. Si falta stock devuelve 409 y no compromete nada."
        ),
        request=ConsolidatedPayloadSerializer,
        responses={201: dict, 200: dict, 400: dict, 409: Shortfalls},
    )
    def post(self, request, emergency_id: int):
        serializer = ConsolidatedPayloadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = serializer.validated_data
        if payload["emergency_id"] != emergency_id:
            raise ValidationError({"emergency_id": "Does not match the URL."})
        result = services.commit(emergency_id, payload)
        code = status.HTTP_201_CREATED if result["created"] else status.HTTP_200_OK
        return Response(result, status=code)


class ReleaseView(APIView):
    permission_classes = [IsSystem]

    @extend_schema(
        tags=["commitments"],
        summary="Liberar los recursos comprometidos en una emergencia",
        description=(
            "Con `ong_tax_id` libera solo las actividades de esa ONG; con el cuerpo vacío cierra "
            "el proyecto completo. Idempotente."
        ),
        request=ReleaseSerializer,
        responses={200: dict},
    )
    def post(self, request, emergency_id: int):
        serializer = ReleaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(services.release(emergency_id, serializer.validated_data.get("ong_tax_id")))
