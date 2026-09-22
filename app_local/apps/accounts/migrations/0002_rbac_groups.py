"""Seed the four RBAC groups (operador_municipal, centro_coordinador,
representante_ong, auditor) into auth.Group.

Idempotent: re-running migrate is a no-op.
"""

from django.contrib.auth.models import Group
from django.db import migrations

from apps.accounts.rbac import ROLE_CHOICES


def create_groups(apps, schema_editor):
    for code, _label in ROLE_CHOICES:
        Group.objects.get_or_create(name=code)


def remove_groups(apps, schema_editor):
    Group.objects.filter(name__in=[c for c, _ in ROLE_CHOICES]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_groups, remove_groups),
    ]
