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


class Offer(models.Model):
    lot = models.ForeignKey("emergencies.Lot", on_delete=models.CASCADE, related_name="offers")
    ong = models.ForeignKey(
        "organizations.ONG",
        on_delete=models.PROTECT,
        related_name="offers",
        help_text="ONG que crea la oferta (la del usuario que la carga).",
    )
    partner_ongs = models.ManyToManyField(
        "organizations.ONG",
        blank=True,
        related_name="partner_offers",
        help_text="Otras ONGs que participan en la oferta (consorcio).",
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

    def __str__(self) -> str:
        return f"Oferta #{self.pk} {self.ong} -> {self.lot}"

    def get_absolute_url(self) -> str:
        return reverse("offers:detail", kwargs={"pk": self.pk})

    def snapshot(self) -> dict:
        return {
            "quantity_committed": self.quantity_committed,
            "notes": self.notes,
            "status": self.status,
            "version": self.version,
            "partner_ong_ids": sorted(self.partner_ongs.values_list("pk", flat=True))
            if self.pk
            else [],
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
