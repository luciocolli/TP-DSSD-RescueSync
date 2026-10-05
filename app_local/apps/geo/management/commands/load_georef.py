"""Load provinces and localities from the committed Georef JSON fixture.

Idempotent: rows are upserted by ``georef_id``. Never touches the network.

Usage:
    python manage.py load_georef
    python manage.py load_georef --file path/to/georef.json
"""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.geo.models import Locality, Province

DEFAULT_FIXTURE = Path(__file__).resolve().parents[2] / "data" / "georef.json"


class Command(BaseCommand):
    help = "Load Province and Locality rows from the committed Georef JSON fixture."

    def add_arguments(self, parser):
        parser.add_argument("--file", default=str(DEFAULT_FIXTURE), help="Fixture path.")

    @transaction.atomic
    def handle(self, *args, **options):
        path = Path(options["file"])
        if not path.exists():
            raise CommandError(f"Fixture not found: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))

        Province.objects.bulk_create(
            [Province(georef_id=p["id"], name=p["name"]) for p in data["provinces"]],
            update_conflicts=True,
            unique_fields=["georef_id"],
            update_fields=["name"],
        )
        province_pks = dict(Province.objects.values_list("georef_id", "pk"))

        Locality.objects.bulk_create(
            [
                Locality(
                    georef_id=loc["id"],
                    name=loc["name"],
                    province_id=province_pks[loc["province_id"]],
                )
                for loc in data["localities"]
            ],
            update_conflicts=True,
            unique_fields=["georef_id"],
            update_fields=["name", "province"],
            batch_size=1000,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Georef loaded: {Province.objects.count()} provinces, "
                f"{Locality.objects.count()} localities."
            )
        )
