"""Seed minimal demo data: RBAC groups + a demo municipality + a demo ONG."""

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import Municipality
from apps.accounts.rbac import ensure_rbac_groups


class Command(BaseCommand):
    help = "Seed minimal demo data: RBAC groups + one municipality + one ONG."

    def handle(self, *args, **options):
        with transaction.atomic():
            ensure_rbac_groups()
            self.stdout.write(self.style.SUCCESS("RBAC groups ensured."))

            muni, created = Municipality.objects.get_or_create(
                name="Municipalidad de La Plata",
                defaults={"province": "Buenos Aires", "contact_email": "demo@laplata.gov.ar"},
            )
            verb = "created" if created else "exists"
            self.stdout.write(self.style.SUCCESS(f"Municipality {verb}: {muni}"))
