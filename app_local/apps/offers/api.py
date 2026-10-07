"""DRF serializers + viewset for offers. Plus the consolidated payload that Bonita consumes."""

from rest_framework import permissions, serializers, viewsets

from .models import Offer


class OfferSerializer(serializers.ModelSerializer):
    ong_name = serializers.CharField(source="ong.name", read_only=True)
    partner_ongs = serializers.SlugRelatedField(many=True, read_only=True, slug_field="name")
    emergency_id = serializers.IntegerField(source="lot.emergency_id", read_only=True)

    class Meta:
        model = Offer
        fields = (
            "id",
            "lot",
            "emergency_id",
            "ong",
            "ong_name",
            "partner_ongs",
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


class OfferViewSet(viewsets.ModelViewSet):
    queryset = Offer.objects.select_related("lot", "ong", "submitted_by").prefetch_related(
        "partner_ongs"
    )
    serializer_class = OfferSerializer
    permission_classes = [permissions.IsAuthenticated]


# Payload that Bonita consumes when its timer expires.
class ConsolidatedOfferSerializer(serializers.ModelSerializer):
    ong_name = serializers.CharField(source="ong.name", default=None, read_only=True)
    partner_ongs = serializers.SlugRelatedField(many=True, read_only=True, slug_field="name")
    resource_type = serializers.CharField(source="lot.resource_type", read_only=True)
    ong_tax_id = serializers.CharField(source="ong.tax_id", read_only=True)
    partner_tax_ids = serializers.SlugRelatedField(
        source="partner_ongs", many=True, read_only=True, slug_field="tax_id"
    )

    class Meta:
        model = Offer
        fields = (
            "id",
            "lot_id",
            "resource_type",
            "ong_id",
            "ong_name",
            "ong_tax_id",
            "partner_ongs",
            "partner_tax_ids",
            "quantity_committed",
            "version",
            "status",
        )
