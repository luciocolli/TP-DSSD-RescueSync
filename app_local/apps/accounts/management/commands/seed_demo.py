"""Seed a complete demo dataset for RescueSync.

Generates realistic demo data so each of the 4 roles (operador_municipal,
centro_coordinador, representante_ong, auditor) can see a populated UI
without manually loading anything via /admin/.

Usage:
    python manage.py seed_demo            # idempotent: get_or_create on natural keys
    python manage.py seed_demo --reset    # wipe seed-owned rows first, then regenerate

ProcessInstances are created via apps.bonita.services.start_emergency_process(),
which is best-effort: if Bonita is not running (the local-dev default) the
ProcessInstance row is still created with status="error" and a populated
last_error. This is the realistic dev state and matches what
bonita:case_list shows in practice.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Municipality
from apps.accounts.rbac import ROLE_AUDITOR, ensure_rbac_groups
from apps.bonita.models import ProcessInstance
from apps.bonita.services import start_emergency_process
from apps.emergencies.models import Emergency, EmergencyStatus, Lot
from apps.geo.models import Locality
from apps.offers.models import Assignment, Notification, Offer, OfferStatus, OfferVersion
from apps.organizations.models import ONG, Certification, InventoryItem

User = get_user_model()

DEMO_PASSWORD = "bpm"

# Usernames from the pre-Bonita-mirror seed; deleted on --reset to clean old dev DBs.
LEGACY_USERNAMES = (
    "op_laplata",
    "op_quilmes",
    "op_pergam",
    "coord_nacional",
    "rep_cruz_roja",
    "rep_caritas",
    "rep_msf",
    "rep_bomberos",
    "auditor",
)

ROLE_LABELS = {
    "operador_municipal": "Operador Municipal",
    "centro_coordinador": "Centro Coordinador Regional",
    "representante_ong": "Representante ONG",
    "auditor": "Auditor / Directivo",
}

# ---------------------------------------------------------------------------
# Data definitions
# ---------------------------------------------------------------------------

MUNICIPALITIES: list[dict[str, Any]] = [
    {
        "name": "Municipalidad de La Plata",
        "province": "Buenos Aires",
        "contact_email": "operador@laplata.gov.ar",
    },
    {
        "name": "Municipalidad de Quilmes",
        "province": "Buenos Aires",
        "contact_email": "operador@quilmes.gov.ar",
    },
    {
        "name": "Municipalidad de Pergamino",
        "province": "Buenos Aires",
        "contact_email": "operador@pergam.gov.ar",
    },
]

# tax_id is the natural key (unique per ONG).
ONGS: list[dict[str, Any]] = [
    {
        "name": "Cruz Roja Argentina",
        "tax_id": "30-12345678-9",
        "contact_email": "contacto@cruzroja.org.ar",
        "contact_phone": "+54 11 5555-1001",
        "address": "Hipolito Yrigoyen 2064, CABA",
    },
    {
        "name": "Caritas Argentina",
        "tax_id": "30-23456789-0",
        "contact_email": "info@caritas.org.ar",
        "contact_phone": "+54 11 5555-1002",
        "address": "Bartolome Mitre 2810, CABA",
    },
    {
        "name": "Medicos Sin Fronteras Argentina",
        "tax_id": "30-34567890-1",
        "contact_email": "msf-arg@msf.org",
        "contact_phone": "+54 11 5555-1003",
        "address": "Av. Corrientes 2543, CABA",
    },
    {
        "name": "Bomberos Voluntarios La Plata",
        "tax_id": "30-45678901-2",
        "contact_email": "bv@laplata.org.ar",
        "contact_phone": "+54 221 555-1004",
        "address": "Calle 50 nro 700, La Plata",
    },
]

# Mirrors app/organizations/RescueSync.xml (Bonita users) plus a Django-only superuser.
# Bonita roles sistema_nacional and auditor_directivo map to the Django "auditor" role.
DEMO_USERS: list[dict[str, Any]] = [
    {
        "username": "admin",
        "first_name": "Admin",
        "last_name": "Sistema",
        "email": "admin@rescuesync.demo",
        "is_superuser": True,
        "role": None,
        "municipality_name": None,
        "ong_tax_id": None,
    },
    {
        "username": "operador.municipal",
        "first_name": "Juan",
        "last_name": "Perez",
        "email": "operador@municipio.gov.ar",
        "is_superuser": False,
        "role": "operador_municipal",
        "municipality_name": "Municipalidad de La Plata",
        "ong_tax_id": None,
    },
    {
        "username": "operador.quilmes",
        "first_name": "Roberto",
        "last_name": "Suarez",
        "email": "operador@quilmes.gov.ar",
        "is_superuser": False,
        "role": "operador_municipal",
        "municipality_name": "Municipalidad de Quilmes",
        "ong_tax_id": None,
    },
    {
        "username": "operador.pergamino",
        "first_name": "Lucia",
        "last_name": "Fernandez",
        "email": "operador@pergamino.gov.ar",
        "is_superuser": False,
        "role": "operador_municipal",
        "municipality_name": "Municipalidad de Pergamino",
        "ong_tax_id": None,
    },
    {
        "username": "coordinador.regional",
        "first_name": "Maria",
        "last_name": "Gomez",
        "email": "coordinador@region.gov.ar",
        "is_superuser": False,
        "role": "centro_coordinador",
        "municipality_name": None,
        "ong_tax_id": None,
    },
    {
        "username": "representante.ong",
        "first_name": "Carlos",
        "last_name": "Lopez",
        "email": "contacto@ong.org",
        "is_superuser": False,
        "role": "representante_ong",
        "municipality_name": None,
        "ong_tax_id": "30-12345678-9",
    },
    {
        "username": "representante.caritas",
        "first_name": "Patricia",
        "last_name": "Vidal",
        "email": "representante@caritas.org.ar",
        "is_superuser": False,
        "role": "representante_ong",
        "municipality_name": None,
        "ong_tax_id": "30-23456789-0",
    },
    {
        "username": "representante.msf",
        "first_name": "Sofia",
        "last_name": "Ruiz",
        "email": "representante@msf.org.ar",
        "is_superuser": False,
        "role": "representante_ong",
        "municipality_name": None,
        "ong_tax_id": "30-34567890-1",
    },
    {
        "username": "representante.bomberos",
        "first_name": "Javier",
        "last_name": "Acosta",
        "email": "representante@bomberoslaplata.org.ar",
        "is_superuser": False,
        "role": "representante_ong",
        "municipality_name": None,
        "ong_tax_id": "30-45678901-2",
    },
    {
        "username": "sistema.nacional",
        "first_name": "Admin",
        "last_name": "Nacion",
        "email": "api@nacion.gov.ar",
        "is_superuser": False,
        "role": "auditor",
        "municipality_name": None,
        "ong_tax_id": None,
    },
    {
        "username": "auditor.directivo",
        "first_name": "Ana",
        "last_name": "Martinez",
        "email": "auditoria@rescuesync.gov.ar",
        "is_superuser": False,
        "role": "auditor",
        "municipality_name": None,
        "ong_tax_id": None,
    },
]

# (tax_id, resource_type, level): one per resource, as the national validation reads them.
# Mirrors app_sistema_nacional seed_nacional CERTIFICATIONS; keep in sync.
CERTIFICATIONS: list[tuple[str, str, str]] = [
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

# (tax_id, resource_type, available_quantity). Mirrors seed_nacional INVENTORY; keep in sync.
INVENTORY: list[tuple[str, str, int]] = [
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

# Emergencies cover all statuses that the dashboard buckets render meaningfully.
EMERGENCIES: list[dict[str, Any]] = [
    {
        "locality": ("Buenos Aires", "Tolosa"),
        "disaster_type": "inundacion",
        "severity": "high",
        "status": EmergencyStatus.REGISTERED,
        "operator_username": "operador.municipal",
        "municipality_name": "Municipalidad de La Plata",
    },
    {
        "locality": ("Buenos Aires", "Quilmes"),
        "disaster_type": "incendio",
        "severity": "critical",
        "status": EmergencyStatus.LOTS_PUBLISHED,
        "operator_username": "operador.quilmes",
        "municipality_name": "Municipalidad de Quilmes",
    },
    {
        "locality": ("Buenos Aires", "Pergamino"),
        "disaster_type": "terremoto",
        "severity": "high",
        "status": EmergencyStatus.AWAITING_VALIDATION,
        "operator_username": "operador.pergamino",
        "municipality_name": "Municipalidad de Pergamino",
    },
    {
        "locality": ("Buenos Aires", "Los Hornos"),
        "disaster_type": "inundacion",
        "severity": "medium",
        "status": EmergencyStatus.ADJUDICATED,
        "operator_username": "operador.municipal",
        "municipality_name": "Municipalidad de La Plata",
    },
    {
        "locality": ("Buenos Aires", "Bernal"),
        "disaster_type": "incendio",
        "severity": "low",
        "status": EmergencyStatus.CLOSED,
        "operator_username": "operador.quilmes",
        "municipality_name": "Municipalidad de Quilmes",
    },
    # Appended last so LOTS indices stay stable: one emergency per later process stage.
    {
        "locality": ("Buenos Aires", "City Bell"),
        "disaster_type": "inundacion",
        "severity": "critical",
        "status": EmergencyStatus.AWAITING_DECISION,
        "operator_username": "operador.municipal",
        "municipality_name": "Municipalidad de La Plata",
    },
    {
        "locality": ("Buenos Aires", "Berisso"),
        "disaster_type": "incendio",
        "severity": "high",
        "status": EmergencyStatus.AWAITING_ADJUDICATION,
        "operator_username": "operador.municipal",
        "municipality_name": "Municipalidad de La Plata",
    },
    {
        "locality": ("Buenos Aires", "Ensenada"),
        "disaster_type": "inundacion",
        "severity": "medium",
        "status": EmergencyStatus.EXECUTING,
        "operator_username": "operador.municipal",
        "municipality_name": "Municipalidad de La Plata",
    },
]


def _emergency_description(spec: dict[str, Any]) -> str:
    """Stable description used as the seed natural key (and for --reset)."""
    province, locality = spec["locality"]
    return f"Emergencia de {spec['disaster_type']} en {locality}, {province}"


# Lots: (emergency_index_in_EMERGENCIES, resource_type, quantity_required, notes)
LOTS: list[tuple[int, str, int, str]] = [
    # E2 (lots_published)
    (1, "alimentos", 1000, "Raciones para 48h"),
    (1, "agua", 5000, "Agua embotellada"),
    (1, "mantas", 200, "Pernocte en centros de evacuacion"),
    # E3 (awaiting_validation)
    (2, "medicamentos", 500, "Antibioticos y analgesicos"),
    (2, "medicos", 50, "Apoyo a hospital regional"),
    # E4 (adjudicated)
    (3, "alimentos", 2000, "Raciones secas"),
    (3, "agua", 10000, "Agua para una semana"),
    (3, "mantas", 500, "Cobertura para damnificados"),
    (3, "enfermeros", 100, "Turnos rotativos"),
    # E5 (closed)
    (4, "alimentos", 300, "Reposicion post-incendio"),
    # E6 (awaiting_decision): lots not covered after the validation
    (5, "medicos", 40, "Guardia en centros de evacuados"),
    (5, "agua", 3000, "Agua segura"),
    # E7 (awaiting_adjudication)
    (6, "alimentos", 500, "Raciones calientes"),
    # E8 (executing)
    (7, "mantas", 300, "Centros de evacuacion"),
    (7, "agua", 2000, "Distribucion barrial"),
]

# Offers: (lot_index_in_LOTS, owner_tax_id, quantity_committed, status, submitted_by_username, notes)
# submitted_by_username must be a representante_ong of the owner ONG. Offers do not tag partner
# ONGs: the consortium is implicit, the ONGs with offers on the same emergency.
OFFERS: list[tuple[int, str, int, str, str, str]] = [
    # E2 lots (idx 0,1,2) - submitted/draft/withdrawn on open emergencies
    (
        0,
        "30-12345678-9",
        500,
        OfferStatus.SUBMITTED,
        "representante.ong",
        "Disponible en deposito CABA",
    ),
    (
        0,
        "30-34567890-1",
        200,
        OfferStatus.WITHDRAWN,
        "representante.msf",
        "Retirada por cambio de prioridades",
    ),
    (
        1,
        "30-34567890-1",
        2000,
        OfferStatus.SUBMITTED,
        "representante.msf",
        "Cisterna disponible",
    ),
    (
        2,
        "30-12345678-9",
        150,
        OfferStatus.SUBMITTED,
        "representante.ong",
        "Logistica conjunta",
    ),
    (0, "30-12345678-9", 50, OfferStatus.DRAFT, "representante.ong", "Borrador inicial"),
    # E3 lots (idx 3,4) - validated
    (3, "30-12345678-9", 300, OfferStatus.VALIDATED, "representante.ong", "Lote inicial"),
    (
        4,
        "30-45678901-2",
        30,
        OfferStatus.VALIDATED,
        "representante.bomberos",
        "Equipo medico combinado",
    ),
    # E4 lots (idx 5,6,7,8) - adjudicated + one rejected
    (
        5,
        "30-23456789-0",
        1500,
        OfferStatus.ADJUDICATED,
        "representante.caritas",
        "Asignado por coordinador",
    ),
    (
        6,
        "30-45678901-2",
        8000,
        OfferStatus.ADJUDICATED,
        "representante.bomberos",
        "Asignado por coordinador",
    ),
    (
        7,
        "30-34567890-1",
        400,
        OfferStatus.ADJUDICATED,
        "representante.msf",
        "Asignado por coordinador",
    ),
    (
        8,
        "30-12345678-9",
        80,
        OfferStatus.REJECTED,
        "representante.ong",
        "Fuera de ventana operativa",
    ),
    # Appended last so OFFER_VERSIONS indices stay stable: a third ONG on the open E2 emergency.
    (
        1,
        "30-23456789-0",
        1500,
        OfferStatus.SUBMITTED,
        "representante.caritas",
        "Bidones desde deposito Quilmes",
    ),
    # E6 (awaiting_decision): medicos covered, agua only as support and short.
    (10, "30-34567890-1", 40, OfferStatus.VALIDATED, "representante.msf", "Medicos de guardia"),
    (11, "30-12345678-9", 1000, OfferStatus.VALIDATED, "representante.ong", "Camion cisterna"),
    # E7 (awaiting_adjudication): two ONGs on the same lot.
    (12, "30-23456789-0", 500, OfferStatus.VALIDATED, "representante.caritas", "Cocina movil"),
    (12, "30-12345678-9", 200, OfferStatus.VALIDATED, "representante.ong", "Refuerzo de raciones"),
    # E8 (executing): Caritas already finished, Cruz Roja still working.
    (13, "30-23456789-0", 300, OfferStatus.ADJUDICATED, "representante.caritas", "Mantas"),
    (14, "30-12345678-9", 2000, OfferStatus.ADJUDICATED, "representante.ong", "Bidones"),
    # E5 (closed)
    (9, "30-23456789-0", 300, OfferStatus.ADJUDICATED, "representante.caritas", "Reposicion"),
]

# National validation result of the seeded offers (see _seed_offers): validated and
# adjudicated offers are primary with every unit enabled unless listed here as support.
SUPPORT_OFFERS = {13, 15}
# Offers whose ONG already marked its activities as finished.
FINISHED_OFFERS = {16, 18}

# OfferVersion snapshots for trazabilidad demo.
# (offer_index_in_OFFERS, version_number, snapshot_dict, changed_by_username)
OFFER_VERSIONS: list[tuple[int, int, dict[str, Any], str]] = [
    (
        5,
        1,
        {"quantity_committed": 300, "notes": "Lote inicial", "status": "submitted", "version": 1},
        "representante.ong",
    ),
    (
        5,
        2,
        {
            "quantity_committed": 400,
            "notes": "Lote revisado: cantidad ampliada",
            "status": "validated",
            "version": 2,
        },
        "representante.ong",
    ),
    (
        0,
        1,
        {
            "quantity_committed": 500,
            "notes": "Disponible en deposito CABA",
            "status": "submitted",
            "version": 1,
        },
        "representante.ong",
    ),
    (
        0,
        2,
        {
            "quantity_committed": 700,
            "notes": "Cantidad ampliada tras revision",
            "status": "submitted",
            "version": 2,
        },
        "representante.ong",
    ),
]


# ---------------------------------------------------------------------------
# Command
# ---------------------------------------------------------------------------


class Command(BaseCommand):
    help = (
        "Seed demo data: municipalities, ONGs, users, emergencies, lots, offers, ProcessInstances."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Wipe seed-owned rows first, then regenerate.",
        )

    # ---------- entrypoint ----------
    def handle(self, *args, **options):
        with transaction.atomic():
            ensure_rbac_groups()
            if not Locality.objects.exists():
                call_command("load_georef", stdout=self.stdout)
            self.stdout.write(self.style.SUCCESS("RBAC groups ensured (idempotent)."))

            if options["reset"]:
                self._reset()

            municipalities = self._seed_municipalities()
            ongs = self._seed_ongs()
            users = self._seed_users(municipalities, ongs)
            self._seed_certifications(ongs)
            self._seed_inventory(ongs)
            emergencies = self._seed_emergencies(users, municipalities)
            lots = self._seed_lots(emergencies)
            offers = self._seed_offers(lots, ongs, users)
            self._seed_offer_versions(offers, users)
            self._seed_notifications(offers)
            self._seed_process_instances(emergencies)

        self._print_summary()

    # ---------- reset ----------
    def _reset(self):
        """Delete seed-owned rows in reverse FK order.

        Scope is restricted to natural keys defined above, so manually-created
        rows (e.g. a custom Emergency in /admin/) are NOT touched.
        """
        self.stdout.write(self.style.WARNING("--reset: wiping seed-owned data..."))

        descriptions = [_emergency_description(e) for e in EMERGENCIES]
        ong_tax_ids = [o["tax_id"] for o in ONGS]
        usernames = [u["username"] for u in DEMO_USERS] + list(LEGACY_USERNAMES)
        muni_names = [m["name"] for m in MUNICIPALITIES]

        seed_emergencies = Emergency.objects.filter(description__in=descriptions)
        ProcessInstance.objects.filter(emergency__in=seed_emergencies).delete()
        seed_offers = Offer.objects.filter(lot__emergency__in=seed_emergencies)
        OfferVersion.objects.filter(offer__in=seed_offers).delete()
        seed_offers.delete()
        Lot.objects.filter(emergency__in=seed_emergencies).delete()
        seed_emergencies.delete()

        InventoryItem.objects.filter(ong__tax_id__in=ong_tax_ids).delete()
        Certification.objects.filter(ong__tax_id__in=ong_tax_ids).delete()
        ONG.objects.filter(tax_id__in=ong_tax_ids).delete()

        User.objects.filter(username__in=usernames).delete()
        Municipality.objects.filter(name__in=muni_names).delete()

    # ---------- helpers ----------
    def _log(self, model_name: str, obj, created: bool) -> None:
        verb = "created" if created else "exists"
        self.stdout.write(f"  [{verb:7}] {model_name}: {obj}")

    # ---------- seeders ----------
    def _seed_municipalities(self) -> dict[str, Municipality]:
        out: dict[str, Municipality] = {}
        for spec in MUNICIPALITIES:
            obj, created = Municipality.objects.get_or_create(
                name=spec["name"],
                defaults={"province": spec["province"], "contact_email": spec["contact_email"]},
            )
            out[spec["name"]] = obj
            self._log("Municipality", obj, created)
        return out

    def _seed_ongs(self) -> dict[str, ONG]:
        out: dict[str, ONG] = {}
        for spec in ONGS:
            obj, created = ONG.objects.get_or_create(
                tax_id=spec["tax_id"],
                defaults={
                    "name": spec["name"],
                    "contact_email": spec["contact_email"],
                    "contact_phone": spec["contact_phone"],
                    "address": spec["address"],
                    "is_active": True,
                },
            )
            out[spec["tax_id"]] = obj
            self._log("ONG", obj, created)
        return out

    def _seed_users(self, municipalities, ongs) -> dict[str, User]:
        out: dict[str, User] = {}
        for spec in DEMO_USERS:
            is_superuser = bool(spec.get("is_superuser"))
            # Superuser needs a valid role to satisfy the CharField choices; ROLE_AUDITOR is a safe neutral default.
            effective_role = spec.get("role") or ROLE_AUDITOR
            muni_name = spec.get("municipality_name")
            ong_tax = spec.get("ong_tax_id")

            obj, created = User.objects.get_or_create(
                username=spec["username"],
                defaults={
                    "email": spec["email"],
                    "first_name": spec["first_name"],
                    "last_name": spec["last_name"],
                    "is_staff": is_superuser,
                    "is_superuser": is_superuser,
                    "role": effective_role,
                    "municipality": municipalities.get(muni_name) if muni_name else None,
                    "ong": ongs.get(ong_tax) if ong_tax else None,
                },
            )
            # Always sync role + FKs + password on every run so changes to the
            # seed definition propagate. Safe because we own these usernames.
            obj.role = effective_role
            obj.municipality = municipalities.get(muni_name) if muni_name else None
            obj.ong = ongs.get(ong_tax) if ong_tax else None
            obj.email = spec["email"]
            obj.first_name = spec["first_name"]
            obj.last_name = spec["last_name"]
            obj.is_staff = is_superuser
            obj.is_superuser = is_superuser
            obj.set_password(DEMO_PASSWORD)
            obj.save()
            out[spec["username"]] = obj
            self._log("User", obj, created)
        return out

    def _seed_certifications(self, ongs) -> None:
        labels = dict(Lot.RESOURCE_CHOICES)
        for tax_id, resource_type, level in CERTIFICATIONS:
            obj, created = Certification.objects.get_or_create(
                ong=ongs[tax_id],
                certification_type=labels[resource_type],
                defaults={"level": level},
            )
            self._log("Certification", obj, created)

    def _seed_inventory(self, ongs) -> None:
        for tax_id, resource_type, qty in INVENTORY:
            obj, created = InventoryItem.objects.get_or_create(
                ong=ongs[tax_id],
                resource_type=resource_type,
                defaults={"available_quantity": qty},
            )
            self._log("InventoryItem", obj, created)

    def _seed_emergencies(self, users, municipalities) -> list[Emergency]:
        out: list[Emergency] = []
        for spec in EMERGENCIES:
            province_name, locality_name = spec["locality"]
            locality = Locality.objects.filter(
                name=locality_name, province__name=province_name
            ).first()
            if locality is None:
                raise RuntimeError(f"Locality not found in Georef data: {spec['locality']}")
            obj, created = Emergency.objects.get_or_create(
                description=_emergency_description(spec),
                operator=users[spec["operator_username"]],
                defaults={
                    "municipality": municipalities[spec["municipality_name"]],
                    "locality": locality,
                    "disaster_type": spec["disaster_type"],
                    "severity": spec["severity"],
                    "status": spec["status"],
                    "convocatoria_window_minutes": 60,
                },
            )
            out.append(obj)
            self._log("Emergency", obj, created)
        return out

    def _seed_lots(self, emergencies) -> list[Lot]:
        out: list[Lot] = []
        for em_idx, resource_type, qty, notes in LOTS:
            em = emergencies[em_idx]
            lot, created = Lot.objects.get_or_create(
                emergency=em,
                resource_type=resource_type,
                defaults={
                    "quantity_required": qty,
                    "notes": notes,
                },
            )
            out.append(lot)
            self._log("Lot", lot, created)
        return out

    def _seed_offers(self, lots, ongs, users) -> list[Offer]:
        out: list[Offer] = []
        for idx, (lot_idx, owner_tax_id, qty, status, submitter, notes) in enumerate(OFFERS):
            lot = lots[lot_idx]
            ong = ongs[owner_tax_id]

            obj = Offer.objects.filter(
                lot=lot,
                ong=ong,
                quantity_committed=qty,
                status=status,
                submitted_by=users[submitter],
                notes=notes,
            ).first()
            created = obj is None
            if created:
                obj = Offer.objects.create(
                    lot=lot,
                    ong=ong,
                    quantity_committed=qty,
                    status=status,
                    notes=notes,
                    submitted_by=users[submitter],
                    submitted_at=timezone.now() if status != OfferStatus.DRAFT else None,
                )
            self._apply_validation(obj, idx)
            out.append(obj)
            self._log("Offer", obj, created)
        return out

    def _apply_validation(self, offer: Offer, idx: int) -> None:
        """Mirror the national validation and the execution progress on a seeded offer."""
        if offer.status in (OfferStatus.VALIDATED, OfferStatus.ADJUDICATED):
            offer.assignment = Assignment.SUPPORT if idx in SUPPORT_OFFERS else Assignment.PRIMARY
            offer.quantity_enabled = offer.quantity_committed
            offer.validation_reasons = ["Datos de demo."]
        elif offer.status == OfferStatus.REJECTED:
            offer.assignment = Assignment.NOT_ENABLED
            offer.quantity_enabled = 0
            offer.validation_reasons = ["Datos de demo."]
        if idx in FINISHED_OFFERS and offer.finished_at is None:
            offer.finished_at = timezone.now()
        offer.save()

    def _seed_notifications(self, offers) -> None:
        """Adjudication notices for the ONGs of the adjudicated emergencies."""
        for offer in offers:
            if offer.status not in (OfferStatus.ADJUDICATED, OfferStatus.REJECTED):
                continue
            selected = offer.status == OfferStatus.ADJUDICATED
            verb = "fue seleccionada" if selected else "no fue seleccionada"
            obj, created = Notification.objects.get_or_create(
                ong=offer.ong,
                emergency=offer.lot.emergency,
                message=(
                    f"Tu oferta #{offer.pk} ({offer.lot.get_resource_type_display()} "
                    f"x{offer.quantity_committed}) para {offer.lot.emergency.zone} {verb}."
                ),
                defaults={"selected": selected},
            )
            self._log("Notification", obj, created)

    def _seed_offer_versions(self, offers, users) -> None:
        for offer_idx, version_number, snapshot, changed_by in OFFER_VERSIONS:
            offer = offers[offer_idx]
            obj, created = OfferVersion.objects.get_or_create(
                offer=offer,
                version_number=version_number,
                defaults={
                    "snapshot": snapshot,
                    "changed_by": users[changed_by],
                },
            )
            self._log("OfferVersion", obj, created)

    def _seed_process_instances(self, emergencies) -> None:
        for em in emergencies:
            instance = start_emergency_process(em)
            self._log("ProcessInstance", instance, instance.bonita_case_id == "")

    # ---------- summary ----------
    def _print_summary(self) -> None:
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("=" * 60))
        self.stdout.write(self.style.SUCCESS("Seed complete. Counts:"))
        for label, qs in [
            ("Municipalities", Municipality.objects.all()),
            ("ONGs", ONG.objects.all()),
            ("Users", User.objects.all()),
            ("Certifications", Certification.objects.all()),
            ("InventoryItems", InventoryItem.objects.all()),
            ("Emergencies", Emergency.objects.all()),
            ("Lots", Lot.objects.all()),
            ("Offers", Offer.objects.all()),
            ("OfferVersions", OfferVersion.objects.all()),
            ("Notifications", Notification.objects.all()),
            ("ProcessInstances", ProcessInstance.objects.all()),
        ]:
            self.stdout.write(f"  {label:<18} {qs.count()}")

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS(f"Demo credentials (password: {DEMO_PASSWORD}):"))
        for spec in DEMO_USERS:
            role_str = (
                "superuser"
                if spec.get("is_superuser")
                else ROLE_LABELS.get(spec.get("role", ""), spec.get("role", ""))
            )
            scope = ""
            if spec.get("municipality_name"):
                scope = f" ({spec['municipality_name'].replace('Municipalidad de ', '')})"
            elif spec.get("ong_tax_id"):
                ong_name = next(
                    (o["name"] for o in ONGS if o["tax_id"] == spec["ong_tax_id"]),
                    spec["ong_tax_id"],
                )
                scope = f" ({ong_name})"
            self.stdout.write(f"  {spec['username']:<18} {role_str}{scope}")

        err_count = ProcessInstance.objects.filter(status="error").count()
        if err_count:
            self.stdout.write("")
            self.stdout.write(
                self.style.WARNING(
                    f"Note: {err_count} ProcessInstance(s) have status=error. "
                    "This is expected when Bonita is not running locally "
                    "(apps.bonita.services.start_emergency_process is best-effort). "
                    "Start Bonita and re-run `make seed-reset` to get status=started."
                )
            )
        self.stdout.write(self.style.SUCCESS("=" * 60))
