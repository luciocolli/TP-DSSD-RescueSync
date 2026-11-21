"""Views for the bonita app: webhook callback from Bonita + dashboard of cases."""

from django.conf import settings
from django.shortcuts import get_object_or_404, render
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.decorators import role_required
from apps.emergencies.models import Emergency, EmergencyStatus
from apps.offers.consortium import expire_pending
from apps.offers.models import Assignment, OfferStatus

from .models import ProcessInstance
from .services import apply_commitment_result, apply_validation_result, consolidated_payload


class OffersByEmergencyView(APIView):
    """GET /api/emergencies/<id>/offers/

    Bonita calls this endpoint when its timer event fires (see enunciado 3.c).
    Returns the consolidated payload of all offers for that emergency.
    Auth: shared token via X-Internal-Token header.
    """

    authentication_classes = []
    permission_classes = []

    @extend_schema(
        tags=["bonita"],
        summary="Payload consolidado de ofertas para una emergencia",
        description=(
            "Bonita invoca este endpoint cuando expira el timer del proceso. "
            "Devuelve todas las ofertas (de cualquier ONG/consorcio) "
            "asociadas a los lotes de la emergencia, mas severidad y lotes para la "
            "API nacional. Por defecto excluye ofertas en borrador o retiradas y "
            "ofertas o lotes con cantidad 0."
        ),
        parameters=[
            OpenApiParameter(
                name="X-Internal-Token",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.HEADER,
                required=True,
                description="Token compartido con Bonita (settings.BONITA_API_TOKEN).",
            ),
            OpenApiParameter(
                name="emergency_id",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.PATH,
                required=True,
                description="ID de la emergencia.",
            ),
            OpenApiParameter(
                name="status",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=False,
                enum=OfferStatus.values,
                description="Devuelve solo las ofertas con este estado (ej. adjudicated).",
            ),
        ],
        responses={200: dict, 400: dict, 403: dict, 404: dict},
    )
    def get(self, request, emergency_id: int):
        token = request.headers.get("X-Internal-Token", "")
        if token != settings.BONITA_API_TOKEN:
            return Response({"detail": "Invalid token"}, status=status.HTTP_403_FORBIDDEN)

        emergency = get_object_or_404(Emergency, pk=emergency_id)

        offer_status = request.query_params.get("status")
        if offer_status is not None and offer_status not in OfferStatus.values:
            return Response({"detail": "Invalid status"}, status=status.HTTP_400_BAD_REQUEST)

        # Si Bonita nos está pidiendo las ofertas, significa que el timer expiró.
        # Bloqueamos la emergencia para que no reciba más ofertas.
        if emergency.status == EmergencyStatus.LOTS_PUBLISHED:
            emergency.status = EmergencyStatus.AWAITING_VALIDATION
            emergency.save(update_fields=["status"])
            expire_pending(emergency)

        return Response(consolidated_payload(emergency, offer_status))


class ValidationProfileSerializer(serializers.Serializer):
    offer_id = serializers.IntegerField(min_value=1)
    assignment = serializers.ChoiceField(choices=Assignment.values)
    quantity_enabled = serializers.IntegerField(min_value=0)
    reasons = serializers.ListField(child=serializers.CharField(), default=list)


class ValidationResultSerializer(serializers.Serializer):
    """Response of the national `POST /api/validations/`, forwarded as is by Bonita."""

    all_lots_covered = serializers.BooleanField()
    offers = ValidationProfileSerializer(many=True)


# Statuses where Bonita may (re)send the validation result.
VALIDATION_STATUSES = (
    EmergencyStatus.AWAITING_VALIDATION,
    EmergencyStatus.AWAITING_DECISION,
    EmergencyStatus.AWAITING_ADJUDICATION,
)


class ValidationResultView(APIView):
    """POST /api/emergencies/<id>/validation/

    Bonita calls it after "Validacion Externa" with the national validation response. The
    offers get their assignment and the emergency moves to the coordinator decision (lots
    not covered) or to the operator adjudication (all lots covered), like the Bonita gateway.
    Auth: shared token via X-Internal-Token header.
    """

    authentication_classes = []
    permission_classes = []

    @extend_schema(
        tags=["bonita"],
        summary="Resultado de la validacion nacional de una emergencia",
        description=(
            "Bonita reenvia aca la respuesta de `POST /api/validations/` del Sistema Nacional. "
            "Las ofertas habilitadas (primary o support) pasan a validadas y las no habilitadas "
            "a rechazadas. La emergencia pasa a esperar la decision del coordinador o la "
            "adjudicacion segun `all_lots_covered`. Idempotente."
        ),
        parameters=[
            OpenApiParameter(
                name="X-Internal-Token",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.HEADER,
                required=True,
                description="Token compartido con Bonita (settings.BONITA_API_TOKEN).",
            ),
        ],
        request=ValidationResultSerializer,
        responses={200: dict, 400: dict, 403: dict, 404: dict, 409: dict},
    )
    def post(self, request, emergency_id: int):
        token = request.headers.get("X-Internal-Token", "")
        if token != settings.BONITA_API_TOKEN:
            return Response({"detail": "Invalid token"}, status=status.HTTP_403_FORBIDDEN)

        emergency = get_object_or_404(Emergency, pk=emergency_id)
        if emergency.status not in VALIDATION_STATUSES:
            return Response(
                {"detail": f"Emergency is {emergency.status}, not awaiting validation"},
                status=status.HTTP_409_CONFLICT,
            )
        serializer = ValidationResultSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = apply_validation_result(emergency, serializer.validated_data)
        return Response(
            {"emergency_id": emergency.id, "status": emergency.status, "updated_offers": updated}
        )


class CommitmentResultSerializer(serializers.Serializer):
    """What the `informarCompromiso` connector sends after "Registrar Compromiso Nacional"."""

    status_code = serializers.IntegerField(allow_null=True)
    body = serializers.JSONField(allow_null=True, required=False, default=None)


class CommitmentResultView(APIView):
    """POST /api/emergencies/<id>/commitment/

    Bonita calls it after "Registrar Compromiso Nacional". When the national system could not
    reserve the resources, the emergency goes back to the operator's adjudication, like the
    gateway "Evaluar compromiso de los recursos" does in Bonita.
    Auth: shared token via X-Internal-Token header.
    """

    authentication_classes = []
    permission_classes = []

    @extend_schema(
        tags=["bonita"],
        summary="Resultado de la reserva de recursos en el Sistema Nacional",
        description=(
            "Bonita informa aca el codigo y la respuesta de `POST /api/emergencies/<id>/"
            "commitments/` del Sistema Nacional. Con 200 o 201 la emergencia sigue adjudicada. "
            "Con cualquier otro codigo vuelve a esperar la adjudicacion: las ofertas habilitadas "
            "se pueden elegir de nuevo, se guardan los faltantes y se avisa a las ONGs. Solo "
            "aplica a emergencias adjudicadas; si no, responde 409 sin cambios."
        ),
        parameters=[
            OpenApiParameter(
                name="X-Internal-Token",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.HEADER,
                required=True,
                description="Token compartido con Bonita (settings.BONITA_API_TOKEN).",
            ),
        ],
        request=CommitmentResultSerializer,
        responses={200: dict, 400: dict, 403: dict, 404: dict, 409: dict},
    )
    def post(self, request, emergency_id: int):
        token = request.headers.get("X-Internal-Token", "")
        if token != settings.BONITA_API_TOKEN:
            return Response({"detail": "Token invalido."}, status=status.HTTP_403_FORBIDDEN)

        emergency = get_object_or_404(Emergency, pk=emergency_id)
        if emergency.status != EmergencyStatus.ADJUDICATED:
            return Response(
                {"detail": "La emergencia no esta adjudicada; no se cambio nada."},
                status=status.HTTP_409_CONFLICT,
            )
        serializer = CommitmentResultSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        apply_commitment_result(emergency, data["status_code"], data["body"])
        return Response({"emergency_id": emergency.id, "status": emergency.status})


@role_required("centro_coordinador", "auditor")
def case_list(request):
    cases = ProcessInstance.objects.select_related(
        "emergency__municipality", "emergency__locality__province"
    ).all()
    return render(request, "bonita/case_list.html", {"cases": cases})
