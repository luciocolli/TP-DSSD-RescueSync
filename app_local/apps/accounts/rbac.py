"""RBAC role constants and helpers.

The four roles mandated by the enunciado map 1:1 to Django Groups.
User.role FK keeps the assignment queryable without scanning Group membership.
"""

from __future__ import annotations

from django.contrib.auth.models import Group

ROLE_OPERADOR = "operador_municipal"
ROLE_COORDINADOR = "centro_coordinador"
ROLE_ONG = "representante_ong"
ROLE_AUDITOR = "auditor"

ROLE_CHOICES = [
    (ROLE_OPERADOR, "Operador Municipal"),
    (ROLE_COORDINADOR, "Centro Coordinador Regional"),
    (ROLE_ONG, "Representante de ONG"),
    (ROLE_AUDITOR, "Auditor / Directivo"),
]

ALL_ROLES = {ROLE_OPERADOR, ROLE_COORDINADOR, ROLE_ONG, ROLE_AUDITOR}


def ensure_rbac_groups() -> list[Group]:
    """Idempotent: create the four role groups if missing."""
    created = []
    for role, _label in ROLE_CHOICES:
        group, was_created = Group.objects.get_or_create(name=role)
        if was_created:
            created.append(group)
    return created


def user_has_role(user, role: str) -> bool:
    if user and user.is_authenticated and getattr(user, "is_superuser", False):
        return True
    return bool(user and user.is_authenticated and getattr(user, "role", None) == role)
