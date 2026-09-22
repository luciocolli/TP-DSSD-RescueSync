"""Local mirror of the Bonita case/process instance we started."""

from __future__ import annotations

from django.db import models


class ProcessInstance(models.Model):
    emergency = models.OneToOneField(
        "emergencies.Emergency",
        on_delete=models.CASCADE,
        related_name="bonita_instance",
    )
    bonita_case_id = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=32, default="started")
    last_error = models.TextField(blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-started_at"]
        verbose_name = "Instancia de proceso Bonita"
        verbose_name_plural = "Instancias de proceso Bonita"

    def __str__(self) -> str:
        return f"Emergency #{self.emergency_id} -> Bonita case {self.bonita_case_id}"
