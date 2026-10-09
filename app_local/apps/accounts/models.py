"""Custom User model with single role FK and optional municipality link."""

from __future__ import annotations

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models

from .rbac import ROLE_CHOICES


class Municipality(models.Model):
    """Municipio afectado. Operadores municipales belong to one."""

    name = models.CharField(max_length=120)
    province = models.CharField(max_length=120, blank=True)
    contact_email = models.EmailField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Municipio"
        verbose_name_plural = "Municipios"

    def __str__(self) -> str:
        return f"{self.name} ({self.province})" if self.province else self.name


class User(AbstractUser):
    role = models.CharField(
        max_length=32,
        choices=ROLE_CHOICES,
        help_text="Rol RBAC del usuario. Determina menus y permisos.",
    )
    municipality = models.ForeignKey(
        Municipality,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="operators",
        help_text="Solo para operadores municipales.",
    )
    ong = models.OneToOneField(
        "organizations.ONG",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="representative",
        help_text="Solo para representantes de ONG.",
    )

    class Meta:
        verbose_name = "Usuario"
        verbose_name_plural = "Usuarios"

    def __str__(self) -> str:
        full = self.get_full_name() or self.username
        return f"{full} [{self.get_role_display()}]"

    def clean(self):
        super().clean()
        if self.role == "representante_ong" and not self.ong_id:
            raise ValidationError(
                {"ong": "Los representantes de ONG deben tener una ONG asignada."}
            )

    # convenience
    @property
    def is_operador(self) -> bool:
        return self.role == "operador_municipal"

    @property
    def is_coordinador(self) -> bool:
        return self.role == "centro_coordinador"

    @property
    def is_representante_ong(self) -> bool:
        return self.role == "representante_ong"

    @property
    def is_auditor(self) -> bool:
        return self.role == "auditor"

    @property
    def organization_name(self) -> str:
        """Municipio del operador o ONG del representante; vacio si el rol no aplica."""
        if self.is_operador and self.municipality_id:
            return self.municipality.name
        if self.is_representante_ong and self.ong_id:
            return self.ong.name
        return ""
