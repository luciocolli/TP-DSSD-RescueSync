"""Offer + OfferVersion + Consortium.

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


class Consortium(models.Model):
    """Asociacion de ONGs para ofertar en conjunto."""

    name = models.CharField(max_length=180)
    lead_ong = models.ForeignKey(
        "organizations.ONG",
        on_delete=models.PROTECT,
        related_name="consortiums_lead",
    )
    members = models.ManyToManyField(
        "organizations.ONG",
        through="ConsortiumMember",
        related_name="consortiums",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Consorcio"
        verbose_name_plural = "Consorcios"

    def __str__(self) -> str:
        return self.name


class ConsortiumMember(models.Model):
    consortium = models.ForeignKey(Consortium, on_delete=models.CASCADE, related_name="memberships")
    ong = models.ForeignKey(
        "organizations.ONG", on_delete=models.CASCADE, related_name="memberships"
    )
    share_percent = models.PositiveIntegerField(default=100)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("consortium", "ong")]
        verbose_name = "Miembro de consorcio"
        verbose_name_plural = "Miembros de consorcio"

    def __str__(self) -> str:
        return f"{self.ong.name} en {self.consortium.name} ({self.share_percent}%)"


class Offer(models.Model):
    lot = models.ForeignKey("emergencies.Lot", on_delete=models.CASCADE, related_name="offers")
    ong = models.ForeignKey(
        "organizations.ONG",
        on_delete=models.PROTECT,
        related_name="offers",
        null=True,
        blank=True,
        help_text="Nulo si la oferta es de un consorcio.",
    )
    consortium = models.ForeignKey(
        Consortium,
        on_delete=models.PROTECT,
        related_name="offers",
        null=True,
        blank=True,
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
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Oferta"
        verbose_name_plural = "Ofertas"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ong__isnull=False) | models.Q(consortium__isnull=False),
                name="offer_has_ong_or_consortium",
            ),
        ]

    def __str__(self) -> str:
        provider = self.ong or self.consortium
        return f"Oferta #{self.pk} {provider} -> {self.lot}"

    def get_absolute_url(self) -> str:
        return reverse("offers:detail", kwargs={"pk": self.pk})

    def snapshot(self) -> dict:
        return {
            "quantity_committed": self.quantity_committed,
            "notes": self.notes,
            "status": self.status,
            "version": self.version,
        }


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
