from rest_framework import serializers

from apps.ongs.models import SEVERITIES

MAX_INT = 2**31 - 1


def _id():
    return serializers.IntegerField(min_value=1, max_value=MAX_INT)


class LotSerializer(serializers.Serializer):
    id = _id()
    resource_type = serializers.CharField()
    quantity_required = serializers.IntegerField(min_value=1, max_value=MAX_INT)


class OfferSerializer(serializers.Serializer):
    id = _id()
    lot_id = _id()
    resource_type = serializers.CharField()
    ong_tax_id = serializers.CharField(allow_blank=True)
    partner_tax_ids = serializers.ListField(
        child=serializers.CharField(allow_blank=True), default=list
    )
    quantity_committed = serializers.IntegerField(min_value=1, max_value=MAX_INT)


class ConsolidatedPayloadSerializer(serializers.Serializer):
    """Payload built by app_local `GET /api/emergencies/<id>/offers/`. Unknown fields are ignored."""

    emergency_id = _id()
    severity = serializers.ChoiceField(choices=SEVERITIES)
    lots = LotSerializer(many=True)
    offers = OfferSerializer(many=True)

    def validate(self, attrs):
        for key in ("lots", "offers"):
            ids = [item["id"] for item in attrs[key]]
            if len(ids) != len(set(ids)):
                raise serializers.ValidationError({key: "Duplicate ids."})
        return attrs


class ReleaseSerializer(serializers.Serializer):
    ong_tax_id = serializers.CharField(required=False)
