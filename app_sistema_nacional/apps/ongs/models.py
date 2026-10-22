from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

# Keep in sync with app_local (apps/emergencies/models.py Lot.RESOURCE_CHOICES).
RESOURCE_TYPES = [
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

# Keep in sync with app_local (Emergency.severity).
SEVERITY_CHOICES = [
    ("low", "Baja"),
    ("medium", "Media"),
    ("high", "Alta"),
    ("critical", "Critica"),
]

LEVELS = ["basic", "intermediate", "advanced"]

# Severities each competence level may serve as primary responder.
LEVEL_RISKS = {
    "basic": ["low", "medium"],
    "intermediate": ["low", "medium", "high"],
    "advanced": ["low", "medium", "high", "critical"],
}


class ONG(models.Model):
    tax_id = models.CharField("CUIT", max_length=20, unique=True)
    name = models.CharField(max_length=200)
    contact_email = models.EmailField(blank=True)
    is_enabled = models.BooleanField(default=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ong",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.tax_id})"


class Certification(models.Model):
    LEVEL_CHOICES = [("basic", "Basico"), ("intermediate", "Intermedio"), ("advanced", "Avanzado")]

    ong = models.ForeignKey(ONG, on_delete=models.CASCADE, related_name="certifications")
    resource_type = models.CharField(max_length=32, choices=RESOURCE_TYPES)
    level = models.CharField(max_length=16, choices=LEVEL_CHOICES)
    valid_until = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["ong", "resource_type"]

    def __str__(self) -> str:
        return f"{self.ong.name}: {self.resource_type} ({self.level})"

    @property
    def is_valid(self) -> bool:
        return self.valid_until is None or self.valid_until >= timezone.localdate()


class Resource(models.Model):
    ong = models.ForeignKey(ONG, on_delete=models.CASCADE, related_name="resources")
    resource_type = models.CharField(max_length=32, choices=RESOURCE_TYPES)
    total_quantity = models.PositiveIntegerField(default=0)
    committed_quantity = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ong", "resource_type"]
        constraints = [
            models.UniqueConstraint(fields=["ong", "resource_type"], name="uniq_ong_resource"),
            models.CheckConstraint(
                condition=Q(committed_quantity__lte=F("total_quantity")),
                name="resource_committed_lte_total",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.ong.name}: {self.resource_type} {self.committed_quantity}/{self.total_quantity}"
        )

    @property
    def available(self) -> int:
        return self.total_quantity - self.committed_quantity
