"""DRF serializers + viewset for offers. Plus the consolidated payload that Bonita consumes."""

from rest_framework import serializers, viewsets

from apps.accounts.decorators import IsInRole
from apps.accounts.rbac import ALL_ROLES, ROLE_ONG, ROLE_OPERADOR

from .models import Offer


class OfferSerializer(serializers.ModelSerializer):
    ong_name = serializers.CharField(source="ong.name", read_only=True)
    emergency_id = serializers.IntegerField(source="lot.emergency_id", read_only=True)

    class Meta:
        model = Offer
        fields = (
            "id",
            "lot",
            "emergency_id",
            "ong",
            "ong_name",
            "quantity_committed",
            "notes",
            "status",
            "version",
            "submitted_by",
            "submitted_at",
        )
        read_only_fields = (
            "status",
            "version",
            "submitted_by",
            "submitted_at",
        )


class OfferViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only: offers are created and versioned from the web form inside the offer window.

    ONG representatives see their ONG's offers, operators the offers on their municipality's
    emergencies, coordinators and auditors all of them.
    """

    queryset = Offer.objects.select_related("lot", "ong", "submitted_by")
    serializer_class = OfferSerializer
    permission_classes = [IsInRole(*ALL_ROLES)]

    def get_queryset(self):
        user = self.request.user
        if user.is_superuser:
            return self.queryset
        if user.role == ROLE_ONG:
            return self.queryset.filter(ong=user.ong_id) if user.ong_id else self.queryset.none()
        if user.role == ROLE_OPERADOR:
            return self.queryset.filter(lot__emergency__municipality=user.municipality_id)
        return self.queryset


# Payload that Bonita consumes when its timer expires.
class ConsolidatedOfferSerializer(serializers.ModelSerializer):
    ong_name = serializers.CharField(source="ong.name", default=None, read_only=True)
    resource_type = serializers.CharField(source="lot.resource_type", read_only=True)
    ong_tax_id = serializers.CharField(source="ong.tax_id", read_only=True)
    # Explicit consortium: only partners that accepted before the window closed.
    partner_tax_ids = serializers.SerializerMethodField()

    class Meta:
        model = Offer
        fields = (
            "id",
            "lot_id",
            "resource_type",
            "ong_id",
            "ong_name",
            "ong_tax_id",
            "partner_tax_ids",
            "quantity_committed",
            "version",
            "status",
        )

    def get_partner_tax_ids(self, offer) -> list[str]:
        return sorted(ong.tax_id for ong in offer.accepted_partners)
