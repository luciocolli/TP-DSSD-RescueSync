"""DRF serializers + viewset for offers. Plus the consolidated payload that Bonita consumes."""

from rest_framework import permissions, serializers, viewsets

from .models import Consortium, Offer


class ConsortiumSerializer(serializers.ModelSerializer):
    class Meta:
        model = Consortium
        fields = ("id", "name", "lead_ong")


class OfferSerializer(serializers.ModelSerializer):
    ong_name = serializers.CharField(source="ong.name", read_only=True)
    consortium_name = serializers.CharField(source="consortium.name", read_only=True)
    emergency_id = serializers.IntegerField(source="lot.emergency_id", read_only=True)

    class Meta:
        model = Offer
        fields = (
            "id",
            "lot",
            "emergency_id",
            "ong",
            "ong_name",
            "consortium",
            "consortium_name",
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
    queryset = Offer.objects.select_related("lot", "ong", "consortium", "submitted_by")
    serializer_class = OfferSerializer
    permission_classes = [permissions.IsAuthenticated]


# Payload that Bonita consumes when its timer expires.
class ConsolidatedOfferSerializer(serializers.ModelSerializer):
    ong_name = serializers.CharField(source="ong.name", default=None, read_only=True)
    consortium_name = serializers.CharField(source="consortium.name", default=None, read_only=True)
    resource_type = serializers.CharField(source="lot.resource_type", read_only=True)

    class Meta:
        model = Offer
        fields = (
            "id",
            "lot_id",
            "resource_type",
            "ong_id",
            "ong_name",
            "consortium_id",
            "consortium_name",
            "quantity_committed",
            "version",
            "status",
        )
