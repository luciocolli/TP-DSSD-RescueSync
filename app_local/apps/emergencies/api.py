"""DRF serializers + viewset for emergencies."""

from rest_framework import serializers, viewsets

from .models import Emergency, Lot


class LotSerializer(serializers.ModelSerializer):
    class Meta:
        model = Lot
        fields = ("id", "resource_type", "quantity_required", "is_support", "notes")


class EmergencySerializer(serializers.ModelSerializer):
    lots = LotSerializer(many=True, read_only=True)
    municipality_name = serializers.CharField(source="municipality.name", read_only=True)

    class Meta:
        model = Emergency
        fields = (
            "id",
            "municipality",
            "municipality_name",
            "disaster_type",
            "severity",
            "zone",
            "description",
            "status",
            "convocatoria_window_minutes",
            "lots",
        )
        read_only_fields = ("status", "municipality", "operator")


class EmergencyViewSet(viewsets.ModelViewSet):
    queryset = Emergency.objects.select_related("municipality").prefetch_related("lots")
    serializer_class = EmergencySerializer
