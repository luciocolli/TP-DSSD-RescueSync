"""Views for the bonita app: webhook callback from Bonita + dashboard of cases."""

from django.conf import settings
from django.shortcuts import get_object_or_404, render
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.decorators import role_required
from apps.emergencies.models import Emergency, EmergencyStatus
from apps.offers.api import ConsolidatedOfferSerializer

from .models import ProcessInstance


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
            "asociadas a los lotes de la emergencia."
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
        ],
        responses={200: dict, 403: dict, 404: dict},
    )
    def get(self, request, emergency_id: int):
        token = request.headers.get("X-Internal-Token", "")
        if token != settings.BONITA_API_TOKEN:
            return Response({"detail": "Invalid token"}, status=status.HTTP_403_FORBIDDEN)

        emergency = get_object_or_404(Emergency, pk=emergency_id)

        # Si Bonita nos está pidiendo las ofertas, significa que el timer expiró.
        # Bloqueamos la emergencia para que no reciba más ofertas.
        if emergency.status == EmergencyStatus.LOTS_PUBLISHED:
            emergency.status = EmergencyStatus.AWAITING_VALIDATION
            emergency.save(update_fields=["status"])

        offers = emergency.lots.prefetch_related("offers__ong", "offers__partner_ongs").all()
        # Flatten: one entry per offer (Bonita will join with its lot)
        flat = []
        for lot in offers:
            for o in lot.offers.all():
                flat.append(o)
        data = ConsolidatedOfferSerializer(flat, many=True).data
        return Response(
            {
                "emergency_id": emergency.id,
                "status": emergency.status,
                "total_lots": emergency.lots.count(),
                "offers": data,
            }
        )


@role_required("centro_coordinador", "auditor")
def case_list(request):
    cases = ProcessInstance.objects.select_related(
        "emergency__municipality", "emergency__locality__province"
    ).all()
    return render(request, "bonita/case_list.html", {"cases": cases})
