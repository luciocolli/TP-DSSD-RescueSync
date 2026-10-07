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
        summary="Validate offers against ONG competences",
        description=(
            "Stateless. Never rejects: every offer gets an assignment (primary, support or "
            "not_enabled) with reasons, and `all_lots_covered` feeds the Bonita gateway."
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
        summary="Commit resources for adjudicated offers",
        description=(
            "Atomic and all-or-nothing, with PostgreSQL row locks. Idempotent per offer. "
            "A shortfall returns 409 and commits nothing."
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
        summary="Release the resources committed to an emergency",
        description=(
            "With `ong_tax_id` releases that ONG's activities only; an empty body closes the "
            "whole project. Idempotent."
        ),
        request=ReleaseSerializer,
        responses={200: dict},
    )
    def post(self, request, emergency_id: int):
        serializer = ReleaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(services.release(emergency_id, serializer.validated_data.get("ong_tax_id")))
