from django.db import models

from apps.ongs.models import Resource


class Commitment(models.Model):
    ACTIVE = "active"
    RELEASED = "released"
    STATUS_CHOICES = [(ACTIVE, "Active"), (RELEASED, "Released")]

    # Ids belong to app_local; this service only stores adjudicated commitments.
    emergency_id = models.PositiveIntegerField(db_index=True)
    offer_id = models.PositiveIntegerField()
    resource = models.ForeignKey(Resource, on_delete=models.PROTECT, related_name="commitments")
    quantity = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["emergency_id", "offer_id", "resource_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["emergency_id", "offer_id", "resource"], name="uniq_commitment_per_offer"
            ),
        ]

    def __str__(self) -> str:
        return f"emergency {self.emergency_id} offer {self.offer_id}: {self.quantity}"
