"""Offer + OfferVersion.

The spec mandates trazabilidad de cambios sobre las ofertas dentro de la
ventana de convocatoria. OfferVersion guarda cada edicion como snapshot.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.urls import reverse


class OfferStatus(models.TextChoices):
    DRAFT = "draft", "Borrador"
    SUBMITTED = "submitted", "Cargada"
    VALIDATED = "validated", "Validada (Nacional)"
    REJECTED = "rejected", "Rechazada"
    ADJUDICATED = "adjudicated", "Adjudicada"
    WITHDRAWN = "withdrawn", "Retirada"


class Assignment(models.TextChoices):
    """Role the national validation gives an offer (no binary rejection)."""

    PRIMARY = "primary", "Principal"
    SUPPORT = "support", "Apoyo"
    NOT_ENABLED = "not_enabled", "No habilitada"


class Offer(models.Model):
    lot = models.ForeignKey("emergencies.Lot", on_delete=models.CASCADE, related_name="offers")
    ong = models.ForeignKey(
        "organizations.ONG",
        on_delete=models.PROTECT,
        related_name="offers",
        help_text="ONG que crea la oferta (la del usuario que la carga).",
    )
    quantity_committed = models.PositiveIntegerField()
    notes = models.CharField(max_length=200, blank=True)
    status = models.CharField(
        max_length=16,
        choices=OfferStatus.choices,
        default=OfferStatus.DRAFT,
    )
    version = models.PositiveIntegerField(default=1)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="offers_submitted",
    )
    submitted_at = models.DateTimeField(null=True, blank=True)
    # Filled by the national validation that Bonita reports (POST /api/emergencies/<id>/validation/).
    assignment = models.CharField(
        "Asignacion nacional", max_length=16, choices=Assignment.choices, blank=True
    )
    quantity_enabled = models.PositiveIntegerField("Cantidad habilitada", null=True, blank=True)
    validation_reasons = models.JSONField("Motivos de la validacion", default=list, blank=True)
    finished_at = models.DateTimeField(
        "Actividades finalizadas", null=True, blank=True, help_text="Lo marca la ONG al terminar."
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Oferta"
        verbose_name_plural = "Ofertas"

    def __str__(self) -> str:
        return f"Oferta #{self.pk} {self.ong} -> {self.lot}"

    def get_absolute_url(self) -> str:
        return reverse("offers:detail", kwargs={"pk": self.pk})

    @property
    def validation_reasons_display(self) -> list[str]:
        """The national validation reasons in Spanish, for the UI."""
        from .reasons import translate_reason  # imports the emergencies and organizations models

        return [translate_reason(r) for r in self.validation_reasons]

    @property
    def quantity_reserved(self) -> int | None:
        """Units the national commit reserved for this offer; None before the commit."""
        split = self.lot.emergency.national_commitments
        if not split:
            return None
        return sum(c["quantity"] for c in split if c.get("offer_id") == self.pk)

    @property
    def accepted_partners(self) -> list:
        """ONGs that accepted to join this offer (uses the partners prefetch when present)."""
        return [p.ong for p in self.partners.all() if p.status == PartnerStatus.ACCEPTED]

    def snapshot(self) -> dict:
        return {
            "quantity_committed": self.quantity_committed,
            "notes": self.notes,
            "status": self.status,
            "version": self.version,
            "partners": (
                [
                    {"ong": p.ong.name, "status": p.status}
                    for p in self.partners.select_related("ong").order_by("ong__name")
                ]
                if self.pk
                else []
            ),
        }


class PartnerStatus(models.TextChoices):
    PENDING = "pending", "Pendiente"
    ACCEPTED = "accepted", "Aceptada"
    REJECTED = "rejected", "Rechazada"
    EXPIRED = "expired", "Vencida"


class OfferPartner(models.Model):
    """Explicit consortium: an ONG the offer owner invites to provide the offer with it.

    Only accepted partners reach the national API; pending ones expire when the window closes.
    """

    offer = models.ForeignKey(Offer, on_delete=models.CASCADE, related_name="partners")
    ong = models.ForeignKey(
        "organizations.ONG", on_delete=models.CASCADE, related_name="offer_invitations"
    )
    status = models.CharField(
        "Estado", max_length=16, choices=PartnerStatus.choices, default=PartnerStatus.PENDING
    )
    invited_at = models.DateTimeField("Invitada", auto_now_add=True)
    responded_at = models.DateTimeField("Respondida", null=True, blank=True)

    class Meta:
        ordering = ["ong__name"]
        unique_together = [("offer", "ong")]
        verbose_name = "ONG asociada"
        verbose_name_plural = "ONGs asociadas"

    def __str__(self) -> str:
        return f"{self.ong} en oferta #{self.offer_id} ({self.get_status_display()})"


class OfferVersion(models.Model):
    """Immutable snapshot of an Offer at a point in time (trazabilidad)."""

    offer = models.ForeignKey(Offer, on_delete=models.CASCADE, related_name="versions")
    version_number = models.PositiveIntegerField()
    snapshot = models.JSONField()
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="offer_versions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version_number"]
        unique_together = [("offer", "version_number")]
        verbose_name = "Version de oferta"
        verbose_name_plural = "Versiones de oferta"

    def __str__(self) -> str:
        return f"Offer #{self.offer_id} v{self.version_number}"

    @property
    def status_display(self) -> str:
        """Spanish label of the status stored in the snapshot (the snapshot keeps the slug)."""
        status = self.snapshot.get("status", "")
        return OfferStatus(status).label if status in OfferStatus.values else status


class Notification(models.Model):
    """In-app notice to an ONG, e.g. whether its offers were selected at adjudication."""

    ong = models.ForeignKey(
        "organizations.ONG", on_delete=models.CASCADE, related_name="notifications"
    )
    emergency = models.ForeignKey(
        "emergencies.Emergency", on_delete=models.CASCADE, related_name="notifications"
    )
    # Set on consortium notices so they link to the offer detail.
    offer = models.ForeignKey(
        Offer, on_delete=models.CASCADE, null=True, blank=True, related_name="notifications"
    )
    message = models.CharField(max_length=255)
    # True or False on adjudication results; None on other notices (new call, voided award).
    selected = models.BooleanField(default=False, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Notificacion"
        verbose_name_plural = "Notificaciones"

    def __str__(self) -> str:
        return f"{self.ong} - {self.message}"
