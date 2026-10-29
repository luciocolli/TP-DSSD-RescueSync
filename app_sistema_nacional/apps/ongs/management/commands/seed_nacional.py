"""Idempotent demo seed: the 4 app_local ONGs, their stock, certifications, the Bonita client
and, when DJANGO_SUPERUSER_USERNAME/PASSWORD are set, the national admin."""

import os

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

from apps.ongs.models import ONG, Certification, Resource
from apps.ongs.permissions import SYSTEM_GROUP

DEMO_PASSWORD = "bpm"  # same as app_local seed_demo and the Bonita default

# Mirrors app_local seed_demo (ONGS and INVENTORY); keep in sync.
ONGS = [
    ("30-12345678-9", "Cruz Roja Argentina", "contacto@cruzroja.org.ar"),
    ("30-23456789-0", "Caritas Argentina", "info@caritas.org.ar"),
    ("30-34567890-1", "Medicos Sin Fronteras Argentina", "msf-arg@msf.org"),
    ("30-45678901-2", "Bomberos Voluntarios La Plata", "bv@laplata.org.ar"),
]

INVENTORY = [
    ("30-12345678-9", "medicos", 12),
    ("30-12345678-9", "alimentos", 800),
    ("30-12345678-9", "agua", 4000),
    ("30-12345678-9", "mantas", 250),
    ("30-23456789-0", "alimentos", 1500),
    ("30-23456789-0", "agua", 6000),
    ("30-23456789-0", "mantas", 400),
    ("30-34567890-1", "medicos", 20),
    ("30-34567890-1", "enfermeros", 30),
    ("30-34567890-1", "medicamentos", 600),
    ("30-45678901-2", "vehiculos", 8),
    ("30-45678901-2", "combustible", 1200),
    ("30-45678901-2", "enfermeros", 10),
]

# Chosen so the demo shows primary, support and not_enabled (Bomberos has no enfermeros cert).
CERTIFICATIONS = [
    ("30-12345678-9", "medicos", "intermediate"),
    ("30-12345678-9", "alimentos", "basic"),
    ("30-12345678-9", "agua", "basic"),
    ("30-12345678-9", "mantas", "basic"),
    ("30-23456789-0", "alimentos", "advanced"),
    ("30-23456789-0", "agua", "advanced"),
    ("30-23456789-0", "mantas", "basic"),
    ("30-34567890-1", "medicos", "advanced"),
    ("30-34567890-1", "medicamentos", "advanced"),
    ("30-34567890-1", "enfermeros", "intermediate"),
    ("30-45678901-2", "vehiculos", "advanced"),
    ("30-45678901-2", "combustible", "intermediate"),
]


class Command(BaseCommand):
    help = (
        "Seed the national system with demo ONGs, the `bonita` system client and the superuser "
        "from DJANGO_SUPERUSER_* (idempotent)."
    )

    def handle(self, *args, **options):
        user_model = get_user_model()

        # get_or_create only: re-running never overrides admin decisions (enabled, stock, validity).
        ongs = {}
        for tax_id, name, email in ONGS:
            ongs[tax_id], _ = ONG.objects.get_or_create(
                tax_id=tax_id, defaults={"name": name, "contact_email": email, "is_enabled": True}
            )
        for tax_id, resource_type, total in INVENTORY:
            Resource.objects.get_or_create(
                ong=ongs[tax_id], resource_type=resource_type, defaults={"total_quantity": total}
            )
        for tax_id, resource_type, level in CERTIFICATIONS:
            Certification.objects.get_or_create(
                ong=ongs[tax_id], resource_type=resource_type, defaults={"level": level}
            )

        group, _ = Group.objects.get_or_create(name=SYSTEM_GROUP)
        bonita, created = user_model.objects.get_or_create(username="bonita")
        bonita.set_password(DEMO_PASSWORD)
        bonita.save()
        bonita.groups.add(group)
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(ongs)} ONGs, {len(INVENTORY)} resources, "
                f"{len(CERTIFICATIONS)} certifications; user 'bonita' "
                f"{'created' if created else 'updated'}."
            )
        )
        self.stdout.write(f"Demo credentials: bonita / {DEMO_PASSWORD}")
        self._seed_superuser(user_model)

    def _seed_superuser(self, user_model):
        """Create or update the admin from the env vars `createsuperuser --noinput` reads.

        The env is the source of truth: re-running resets the password, so rotating it is
        changing the variable and restarting.
        """
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME")
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD")
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "")
        if not username or not password:
            return
        user = user_model.objects.filter(username=username).first()
        if user is None:
            user_model.objects.create_superuser(username, email, password)
            self.stdout.write(self.style.SUCCESS(f"Superuser '{username}' created."))
            return
        # Never promote an existing account (e.g. `bonita` or a user left by an older onboarding).
        if not user.is_superuser:
            self.stdout.write(
                self.style.WARNING(
                    f"User '{username}' exists and is not a superuser; left unchanged."
                )
            )
            return
        user.set_password(password)
        if email:
            user.email = email
        user.save()
        self.stdout.write(self.style.SUCCESS(f"Superuser '{username}' updated."))
