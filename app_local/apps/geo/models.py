"""Province + Locality, seeded from the public Georef dataset (apis.datos.gob.ar)."""

from __future__ import annotations

from django.db import models


class Province(models.Model):
    georef_id = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=120)

    class Meta:
        ordering = ["name"]
        verbose_name = "Provincia"
        verbose_name_plural = "Provincias"

    def __str__(self) -> str:
        return self.name


class Locality(models.Model):
    georef_id = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=160)
    province = models.ForeignKey(Province, on_delete=models.CASCADE, related_name="localities")

    class Meta:
        ordering = ["name"]
        verbose_name = "Localidad"
        verbose_name_plural = "Localidades"

    def __str__(self) -> str:
        return f"{self.name}, {self.province.name}"
