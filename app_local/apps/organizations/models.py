"""ONG + Certification + InventoryItem."""

from __future__ import annotations

from django.db import models


class ONG(models.Model):
    name = models.CharField(max_length=180, unique=True)
    tax_id = models.CharField("CUIT", max_length=20, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=40, blank=True)
    address = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "ONG"
        verbose_name_plural = "ONGs"

    def __str__(self) -> str:
        return self.name


class Certification(models.Model):
    """Habilitacion que la ONG declara. La API Nacional valida nivel."""

    LEVEL_CHOICES = [
        ("basic", "Basico"),
        ("intermediate", "Intermedio"),
        ("advanced", "Avanzado"),
    ]
    ong = models.ForeignKey(ONG, on_delete=models.CASCADE, related_name="certifications")
    certification_type = models.CharField(max_length=80)
    level = models.CharField(max_length=16, choices=LEVEL_CHOICES, default="basic")
    valid_until = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["ong", "certification_type"]
        verbose_name = "Certificacion"
        verbose_name_plural = "Certificaciones"

    def __str__(self) -> str:
        return f"{self.certification_type} ({self.get_level_display()}) - {self.ong.name}"


class InventoryItem(models.Model):
    ong = models.ForeignKey(ONG, on_delete=models.CASCADE, related_name="inventory")
    resource_type = models.CharField(max_length=80)
    available_quantity = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ong", "resource_type"]
        verbose_name = "Item de inventario"
        verbose_name_plural = "Inventario"

    def __str__(self) -> str:
        return f"{self.resource_type} x{self.available_quantity} ({self.ong.name})"
