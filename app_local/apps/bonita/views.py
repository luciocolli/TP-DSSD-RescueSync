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
from apps.offers.models import Offer, OfferStatus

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

        # The national API requires quantities >= 1, so empty offers and empty lots are left out.
        offers = (
            Offer.objects.filter(
                lot__emergency=emergency,
                lot__quantity_required__gte=1,
                quantity_committed__gte=1,
            )
            .select_related("lot", "ong")
            .prefetch_related("partner_ongs")
            .order_by("pk")
        )
        if offer_status is not None:
            offers = offers.filter(status=offer_status)
        else:
            offers = offers.exclude(status__in=[OfferStatus.DRAFT, OfferStatus.WITHDRAWN])
        return Response(
            {
                "emergency_id": emergency.id,
                "status": emergency.status,
                "severity": emergency.severity,
                "total_lots": emergency.lots.count(),
                "lots": list(
                    emergency.lots.filter(quantity_required__gte=1).values(
                        "id", "resource_type", "quantity_required"
                    )
                ),
                "offers": ConsolidatedOfferSerializer(offers, many=True).data,
            }
        )


@role_required("centro_coordinador", "auditor")
def case_list(request):
    cases = ProcessInstance.objects.select_related(
        "emergency__municipality", "emergency__locality__province"
    ).all()
    return render(request, "bonita/case_list.html", {"cases": cases})
