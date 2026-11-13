"""DRF serializers + viewset for emergencies."""

from rest_framework import serializers, viewsets

from apps.accounts.decorators import IsInRole
from apps.accounts.rbac import ROLE_AUDITOR, ROLE_COORDINADOR, ROLE_OPERADOR

from .models import Emergency, Lot


class LotSerializer(serializers.ModelSerializer):
    class Meta:
        model = Lot
        fields = ("id", "resource_type", "quantity_required", "notes")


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
            "locality",
            "zone",
            "description",
            "status",
            "convocatoria_window_minutes",
            "lots",
        )
        read_only_fields = ("status", "municipality", "operator", "zone")


class EmergencyViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only: emergencies are created from the web form, which also starts the Bonita case.

    Operators only see their municipality; ONG representatives have no access.
    """

    queryset = Emergency.objects.select_related(
        "municipality", "locality__province"
    ).prefetch_related("lots")
    serializer_class = EmergencySerializer
    permission_classes = [IsInRole(ROLE_OPERADOR, ROLE_COORDINADOR, ROLE_AUDITOR)]

    def get_queryset(self):
        user = self.request.user
        if user.role == ROLE_OPERADOR and not user.is_superuser:
            return self.queryset.filter(municipality=user.municipality_id)
        return self.queryset
