"""Emergency + Lot models.

Severity and disaster_type mirror the Bonita process variables.
"""

from __future__ import annotations

from django.apps import apps
from django.conf import settings
from django.db import models
from django.urls import reverse


class Severity(models.TextChoices):
    LOW = "low", "Baja"
    MEDIUM = "medium", "Media"
    HIGH = "high", "Alta"
    CRITICAL = "critical", "Critica"


class DisasterType(models.TextChoices):
    FLOOD = "inundacion", "Inundacion"
    FIRE = "incendio", "Incendio"
    EARTHQUAKE = "terremoto", "Terremoto"
    OTHER = "otro", "Otro"


class EmergencyStatus(models.TextChoices):
    REGISTERED = "registered", "Registrada"
    LOTS_PUBLISHED = "lots_published", "Lotes publicados"
    AWAITING_VALIDATION = "awaiting_validation", "Esperando validacion"
    AWAITING_DECISION = "awaiting_decision", "Esperando decision del coordinador"
    AWAITING_ADJUDICATION = "awaiting_adjudication", "Esperando adjudicacion"
    ADJUDICATED = "adjudicated", "Adjudicada"
    EXECUTING = "executing", "En ejecucion"
    CLOSED = "closed", "Cerrada"


# Offer statuses shown to other ONGs (drafts, withdrawn and rejected offers stay private).
# Plain strings to avoid importing apps.offers (it imports this module).
VISIBLE_OFFER_STATUSES = ("submitted", "validated", "adjudicated")
# Offer assignments that the national validation enabled (plain strings, same reason).
ENABLED_ASSIGNMENTS = ("primary", "support")


class Emergency(models.Model):
    municipality = models.ForeignKey(
        "accounts.Municipality",
        on_delete=models.PROTECT,
        related_name="emergencies",
    )
    operator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="registered_emergencies",
        limit_choices_to={"role": "operador_municipal"},
    )
    disaster_type = models.CharField(max_length=32, choices=DisasterType.choices)
    severity = models.CharField(max_length=16, choices=Severity.choices)
    locality = models.ForeignKey(
        "geo.Locality",
        on_delete=models.PROTECT,
        related_name="emergencies",
        null=True,
        help_text="Localidad afectada",
    )
    description = models.TextField(blank=True)
    status = models.CharField(
        max_length=32,
        choices=EmergencyStatus.choices,
        default=EmergencyStatus.REGISTERED,
    )
    convocatoria_window_minutes = models.PositiveIntegerField(
        default=60,
        help_text="Tiempo que tienen las ONGs para cargar sus ofertas.",
    )
    # What the national commitment could not reserve; the operator adjudicates again.
    commitment_shortfalls = models.JSONField(
        "Faltantes de la reserva nacional", default=list, blank=True
    )
    # Per-ONG split of the national commitment ({offer_id, ong_tax_id, resource_type, quantity}).
    national_commitments = models.JSONField(
        "Reparto de la reserva nacional", default=list, blank=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Emergencia"
        verbose_name_plural = "Emergencias"

    def __str__(self) -> str:
        return f"[{self.get_severity_display()}] {self.zone} - {self.municipality.name}"

    @property
    def zone(self) -> str:
        """Human readable affected zone: "Locality, Province"."""
        if self.locality_id is None:
            return "Sin zona"
        return f"{self.locality.name}, {self.locality.province.name}"

    def get_absolute_url(self) -> str:
        return reverse("emergencies:detail", kwargs={"pk": self.pk})

    def visible_offers(self):
        """Offers on this emergency that other ONGs may see (submitted or further along)."""
        offer_model = apps.get_model("offers", "Offer")
        return (
            offer_model.objects.filter(lot__emergency=self, status__in=VISIBLE_OFFER_STATUSES)
            .select_related("lot", "ong")
            .prefetch_related("partners__ong")
            .order_by("lot__resource_type", "lot_id", "ong__name", "pk")
        )

    @property
    def partner_ongs(self):
        """ONGs participating in this emergency: those with a visible offer on any of its lots.

        Offer owners only; the explicit partners of each offer live in Offer.partners.
        """
        ong_model = apps.get_model("organizations", "ONG")
        return (
            ong_model.objects.filter(
                offers__lot__emergency=self, offers__status__in=VISIBLE_OFFER_STATUSES
            )
            .distinct()
            .order_by("name")
        )


class Lot(models.Model):
    """Lote de Necesidades: paquete que el coordinador desglosa de una emergencia."""

    RESOURCE_CHOICES = [
        ("medicos", "Medicos / Paramédicos"),
        ("enfermeros", "Enfermeros"),
        ("alimentos", "Raciones de alimento"),
        ("agua", "Agua potable (litros)"),
        ("medicamentos", "Medicamentos"),
        ("mantas", "Mantas / abrigo"),
        ("vehiculos", "Vehiculos"),
        ("combustible", "Combustible (litros)"),
        ("otros", "Otros"),
    ]
    emergency = models.ForeignKey(Emergency, on_delete=models.CASCADE, related_name="lots")
    resource_type = models.CharField(max_length=32, choices=RESOURCE_CHOICES)
    quantity_required = models.PositiveIntegerField()
    notes = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["emergency", "resource_type"]
        verbose_name = "Lote"
        verbose_name_plural = "Lotes"

    def __str__(self) -> str:
        return f"{self.get_resource_type_display()} x{self.quantity_required} ({self.emergency})"

    @property
    def quantity_reserved(self) -> int | None:
        """Units the national commit reserved for this lot's offers; None before the commit."""
        split = self.emergency.national_commitments
        if not split:
            return None
        offer_ids = {o.pk for o in self.offers.all()}
        return sum(c["quantity"] for c in split if c.get("offer_id") in offer_ids)

    # Coverage from the national validation, computed like the national API does:
    # a lot is covered when it has a primary offer and enough enabled units.
    # They read self.offers.all() so a prefetch_related("offers") avoids extra queries.
    @property
    def quantity_enabled(self) -> int:
        return sum(
            o.quantity_enabled or 0
            for o in self.offers.all()
            if o.assignment in ENABLED_ASSIGNMENTS
        )

    @property
    def has_primary(self) -> bool:
        return any(o.assignment == "primary" for o in self.offers.all())

    @property
    def is_covered(self) -> bool:
        return self.has_primary and self.quantity_enabled >= self.quantity_required
