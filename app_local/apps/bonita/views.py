"""Views for the bonita app: webhook callback from Bonita + dashboard of cases."""

from django.conf import settings
from django.shortcuts import get_object_or_404, render
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.decorators import role_required
from apps.emergencies.models import Emergency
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

    def get(self, request, emergency_id: int):
        token = request.headers.get("X-Internal-Token", "")
        if token != settings.BONITA_API_TOKEN:
            return Response({"detail": "Invalid token"}, status=status.HTTP_403_FORBIDDEN)

        emergency = get_object_or_404(Emergency, pk=emergency_id)
        offers = emergency.lots.prefetch_related("offers__ong", "offers__consortium").all()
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
    cases = ProcessInstance.objects.select_related("emergency__municipality").all()
    return render(request, "bonita/case_list.html", {"cases": cases})
