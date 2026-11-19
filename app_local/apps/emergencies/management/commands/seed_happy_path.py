"""Clean slate for the happy path: one emergency whose offers the national API fully covers.

Deletes every emergency (rows only: ids keep growing, so they never collide with commitments the
national API still holds), restores the demo ONGs' inventory and certifications, and publishes
one emergency in Bonita as operador.municipal and coordinador.regional would from the UI.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.management.commands.seed_demo import (
    CERTIFICATIONS,
    DEMO_PASSWORD,
    INVENTORY,
)
from apps.bonita.services import TASK_LOTS, complete_task, start_emergency_process
from apps.emergencies.models import Emergency, EmergencyStatus, Lot, Severity
from apps.geo.models import Locality
from apps.offers.models import OfferStatus
from apps.organizations.models import ONG, Certification, InventoryItem

# Severity high: Caritas (advanced) and MSF (advanced) are primary, Cruz Roja (basic) support.
LOTS = [("alimentos", 1000), ("agua", 3000), ("medicos", 15)]
# (resource_type, rep username, quantity); every lot reaches its quantity with a primary.
OFFERS = [
    ("alimentos", "representante.caritas", 1000),
    ("agua", "representante.caritas", 2000),
    ("agua", "representante.ong", 1000),
    ("medicos", "representante.msf", 15),
]
USERNAMES = ["operador.municipal", "coordinador.regional"] + [u for _, u, _ in OFFERS]


class Command(BaseCommand):
    help = "Delete every emergency and publish one ready for the happy path (needs seed_demo)."

    def add_arguments(self, parser):
        parser.add_argument("--window", type=int, default=2, help="Offer window in minutes.")
        parser.add_argument("--no-bonita", action="store_true", help="Skip the Bonita calls.")

    def handle(self, *args, **options):
        users = {u.username: u for u in get_user_model().objects.filter(username__in=USERNAMES)}
        missing = set(USERNAMES) - set(users)
        if missing:
            raise CommandError(f"Faltan usuarios {sorted(missing)}: correr seed_demo primero.")
        locality = Locality.objects.filter(name="La Plata", province__name="Buenos Aires").first()
        if locality is None:
            raise CommandError("Falta la localidad La Plata: correr load_georef primero.")

        with transaction.atomic():
            deleted = Emergency.objects.count()
            Emergency.objects.all().delete()
            self._reset_ongs()
            operator = users["operador.municipal"]
            emergency = Emergency.objects.create(
                municipality=operator.municipality,
                operator=operator,
                locality=locality,
                disaster_type="inundacion",
                severity=Severity.HIGH,
                description="Emergencia de prueba del camino feliz (seed_happy_path).",
                convocatoria_window_minutes=options["window"],
                status=EmergencyStatus.LOTS_PUBLISHED,
            )
            lots = {
                rt: Lot.objects.create(emergency=emergency, resource_type=rt, quantity_required=q)
                for rt, q in LOTS
            }
            for rt, username, quantity in OFFERS:
                rep = users[username]
                lots[rt].offers.create(
                    ong=rep.ong,
                    quantity_committed=quantity,
                    status=OfferStatus.SUBMITTED,
                    submitted_by=rep,
                    submitted_at=timezone.now(),
                )

        self.stdout.write(self.style.SUCCESS(f"Emergencias borradas: {deleted}."))
        self.stdout.write(
            self.style.SUCCESS(f"Emergencia #{emergency.pk} creada en 'Lotes publicados'.")
        )
        if not options["no_bonita"]:
            self._publish_in_bonita(emergency, users)
        self._print_next_steps(emergency)

    def _reset_ongs(self):
        """Inventory and certifications back to seed_demo, mirroring the national seed."""
        ongs = {o.tax_id: o for o in ONG.objects.filter(tax_id__in={t for t, _, _ in INVENTORY})}
        for tax_id, resource_type, quantity in INVENTORY:
            InventoryItem.objects.update_or_create(
                ong=ongs[tax_id],
                resource_type=resource_type,
                defaults={"available_quantity": quantity},
            )
        Certification.objects.filter(ong__in=ongs.values()).delete()
        labels = dict(Lot.RESOURCE_CHOICES)
        Certification.objects.bulk_create(
            Certification(ong=ongs[tax_id], certification_type=labels[rt], level=level)
            for tax_id, rt, level in CERTIFICATIONS
        )

    def _publish_in_bonita(self, emergency, users):
        """Same calls as emergency_create and lot_create, with each role's credentials."""
        instance = start_emergency_process(
            emergency, username=users["operador.municipal"].username, password=DEMO_PASSWORD
        )
        started = instance.status == "started"
        self.stdout.write(
            f"Bonita, inicio del caso: {'OK' if started else 'ERROR'}"
            f" {instance.bonita_case_id or instance.last_error}"
        )
        # complete_task retries until the lot task appears after "Registrar Emergencia".
        published = started and complete_task(
            emergency,
            TASK_LOTS,
            username=users["coordinador.regional"].username,
            password=DEMO_PASSWORD,
        )
        self.stdout.write(f"Bonita, publicacion de lotes: {'OK' if published else 'ERROR'}")

    def _print_next_steps(self, emergency):
        self.stdout.write(
            "\nAntes de probar: el Sistema Nacional tiene que estar restablecido "
            "(seed_nacional --reset o, en Render, la accion de admin 'Restablecer datos de demo'), "
            "y conviene borrar los casos abiertos viejos en el portal de Bonita.\n"
            f"\nSiguientes pasos (todos con password {DEMO_PASSWORD}):\n"
            f"  1. Esperar {emergency.convocatoria_window_minutes} min: la emergencia pasa a "
            "'Esperando adjudicacion' con las 4 ofertas validadas.\n"
            "  2. operador.municipal -> Adjudicar ofertas (una por lote).\n"
            "  3. coordinador.regional -> Iniciar ejecucion (Monitoreo muestra HTTP 201).\n"
            "  4. representante.caritas, representante.ong y representante.msf -> "
            "Marcar actividades finalizadas. La ultima cierra la emergencia y libera el stock."
        )
