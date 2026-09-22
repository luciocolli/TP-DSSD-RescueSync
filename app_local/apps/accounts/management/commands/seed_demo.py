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

import datetime as dt
from typing import Any

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Municipality
from apps.accounts.rbac import ROLE_AUDITOR, ensure_rbac_groups
from apps.bonita.models import ProcessInstance
from apps.bonita.services import start_emergency_process
from apps.emergencies.models import Emergency, EmergencyStatus, Lot
from apps.offers.models import (
    Consortium,
    ConsortiumMember,
    Offer,
    OfferStatus,
    OfferVersion,
)
from apps.organizations.models import ONG, Certification, InventoryItem

User = get_user_model()

DEMO_PASSWORD = "rescuesync1234"
TODAY = dt.date.today()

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

# One user per role + 3 operadores + 4 reps + superuser.
DEMO_USERS: list[dict[str, Any]] = [
    {
        "username": "admin",
        "first_name": "Admin",
        "last_name": "Sistema",
        "is_superuser": True,
        "role": None,
        "municipality_name": None,
        "ong_tax_id": None,
    },
    {
        "username": "op_laplata",
        "first_name": "Maria",
        "last_name": "Gomez",
        "is_superuser": False,
        "role": "operador_municipal",
        "municipality_name": "Municipalidad de La Plata",
        "ong_tax_id": None,
    },
    {
        "username": "op_quilmes",
        "first_name": "Carlos",
        "last_name": "Perez",
        "is_superuser": False,
        "role": "operador_municipal",
        "municipality_name": "Municipalidad de Quilmes",
        "ong_tax_id": None,
    },
    {
        "username": "op_pergam",
        "first_name": "Lucia",
        "last_name": "Fernandez",
        "is_superuser": False,
        "role": "operador_municipal",
        "municipality_name": "Municipalidad de Pergamino",
        "ong_tax_id": None,
    },
    {
        "username": "coord_nacional",
        "first_name": "Roberto",
        "last_name": "Suarez",
        "is_superuser": False,
        "role": "centro_coordinador",
        "municipality_name": None,
        "ong_tax_id": None,
    },
    {
        "username": "rep_cruz_roja",
        "first_name": "Ana",
        "last_name": "Lopez",
        "is_superuser": False,
        "role": "representante_ong",
        "municipality_name": None,
        "ong_tax_id": "30-12345678-9",
    },
    {
        "username": "rep_caritas",
        "first_name": "Diego",
        "last_name": "Martinez",
        "is_superuser": False,
        "role": "representante_ong",
        "municipality_name": None,
        "ong_tax_id": "30-23456789-0",
    },
    {
        "username": "rep_msf",
        "first_name": "Sofia",
        "last_name": "Ruiz",
        "is_superuser": False,
        "role": "representante_ong",
        "municipality_name": None,
        "ong_tax_id": "30-34567890-1",
    },
    {
        "username": "rep_bomberos",
        "first_name": "Javier",
        "last_name": "Acosta",
        "is_superuser": False,
        "role": "representante_ong",
        "municipality_name": None,
        "ong_tax_id": "30-45678901-2",
    },
    {
        "username": "auditor",
        "first_name": "Patricia",
        "last_name": "Vidal",
        "is_superuser": False,
        "role": "auditor",
        "municipality_name": None,
        "ong_tax_id": None,
    },
]

# (tax_id, certification_type, level, months_valid)
CERTIFICATIONS: list[tuple[str, str, str, int]] = [
    ("30-12345678-9", "Atencion primaria", "intermediate", 12),
    ("30-12345678-9", "Logistica humanitaria", "basic", 8),
    ("30-23456789-0", "Asistencia alimentaria", "advanced", 18),
    ("30-23456789-0", "Apoyo psicosocial", "basic", 6),
    ("30-34567890-1", "Atencion medica emergencia", "advanced", 18),
    ("30-34567890-1", "Triaje hospitalario", "intermediate", 10),
    ("30-45678901-2", "Rescate urbano", "advanced", 14),
    ("30-45678901-2", "Manejo de incendios", "intermediate", 10),
]

# (tax_id, resource_type, available_quantity)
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

# Each consortium: lead ONG + members with share split.
CONSORTIUMS: list[dict[str, Any]] = [
    {
        "name": "Consorcio Buenos Aires Solidaria",
        "lead_tax_id": "30-12345678-9",
        "members": [("30-23456789-0", 60), ("30-34567890-1", 40)],
    },
    {
        "name": "Consorcio Delta",
        "lead_tax_id": "30-45678901-2",
        "members": [("30-12345678-9", 50), ("30-23456789-0", 50)],
    },
]

# Emergencies cover all statuses that the dashboard buckets render meaningfully.
EMERGENCIES: list[dict[str, Any]] = [
    {
        "zone": "Barrio Tolosa, La Plata",
        "disaster_type": "inundacion",
        "severity": "high",
        "status": EmergencyStatus.REGISTERED,
        "operator_username": "op_laplata",
        "municipality_name": "Municipalidad de La Plata",
    },
    {
        "zone": "Casco Urbano, Quilmes",
        "disaster_type": "incendio",
        "severity": "critical",
        "status": EmergencyStatus.LOTS_PUBLISHED,
        "operator_username": "op_quilmes",
        "municipality_name": "Municipalidad de Quilmes",
    },
    {
        "zone": "Cuenca Arroyo Pergamino",
        "disaster_type": "terremoto",
        "severity": "high",
        "status": EmergencyStatus.AWAITING_VALIDATION,
        "operator_username": "op_pergam",
        "municipality_name": "Municipalidad de Pergamino",
    },
    {
        "zone": "Los Hornos, La Plata",
        "disaster_type": "inundacion",
        "severity": "medium",
        "status": EmergencyStatus.ADJUDICATED,
        "operator_username": "op_laplata",
        "municipality_name": "Municipalidad de La Plata",
    },
    {
        "zone": "Bernal Este, Quilmes",
        "disaster_type": "incendio",
        "severity": "low",
        "status": EmergencyStatus.CLOSED,
        "operator_username": "op_quilmes",
        "municipality_name": "Municipalidad de Quilmes",
    },
]

# Lots: (emergency_index_in_EMERGENCIES, resource_type, quantity_required, notes, is_support)
LOTS: list[tuple[int, str, int, str, bool]] = [
    # E2 (lots_published)
    (1, "alimentos", 1000, "Raciones para 48h", False),
    (1, "agua", 5000, "Agua embotellada", False),
    (1, "mantas", 200, "Pernocte en centros de evacuacion", False),
    # E3 (awaiting_validation)
    (2, "medicamentos", 500, "Antibioticos y analgesicos", False),
    (2, "medicos", 50, "Apoyo a hospital regional", True),
    # E4 (adjudicated)
    (3, "alimentos", 2000, "Raciones secas", False),
    (3, "agua", 10000, "Agua para una semana", False),
    (3, "mantas", 500, "Cobertura para damnificados", False),
    (3, "enfermeros", 100, "Turnos rotativos", False),
    # E5 (closed)
    (4, "alimentos", 300, "Reposicion post-incendio", False),
]

# Offers: (lot_index_in_LOTS, provider_tuple, quantity_committed, status, submitted_by_username, notes)
# provider_tuple is ("ong", tax_id) or ("consortium", consortium_name).
# submitted_by_username must be a representante_ong that owns the lead ONG
# (for consortium offers, the lead's rep is the natural submitter).
OFFERS: list[tuple[int, tuple[str, str], int, str, str, str]] = [
    # E2 lots (idx 0,1,2) - submitted/draft/withdrawn on open emergencies
    (
        0,
        ("ong", "30-12345678-9"),
        500,
        OfferStatus.SUBMITTED,
        "rep_cruz_roja",
        "Disponible en deposito CABA",
    ),
    (
        0,
        ("ong", "30-34567890-1"),
        200,
        OfferStatus.WITHDRAWN,
        "rep_msf",
        "Retirada por cambio de prioridades",
    ),
    (1, ("ong", "30-34567890-1"), 2000, OfferStatus.SUBMITTED, "rep_msf", "Cisterna disponible"),
    (
        2,
        ("consortium", "Consorcio Buenos Aires Solidaria"),
        150,
        OfferStatus.SUBMITTED,
        "rep_cruz_roja",
        "Logistica conjunta",
    ),
    (0, ("ong", "30-12345678-9"), 50, OfferStatus.DRAFT, "rep_cruz_roja", "Borrador inicial"),
    # E3 lots (idx 3,4) - validated
    (3, ("ong", "30-12345678-9"), 300, OfferStatus.VALIDATED, "rep_cruz_roja", "Lote inicial"),
    (
        4,
        ("consortium", "Consorcio Delta"),
        30,
        OfferStatus.VALIDATED,
        "rep_bomberos",
        "Equipo medico combinado",
    ),
    # E4 lots (idx 5,6,7,8) - adjudicated + one rejected
    (
        5,
        ("ong", "30-23456789-0"),
        1500,
        OfferStatus.ADJUDICATED,
        "rep_caritas",
        "Asignado por coordinador",
    ),
    (
        6,
        ("consortium", "Consorcio Delta"),
        8000,
        OfferStatus.ADJUDICATED,
        "rep_bomberos",
        "Asignado por coordinador",
    ),
    (
        7,
        ("ong", "30-34567890-1"),
        400,
        OfferStatus.ADJUDICATED,
        "rep_msf",
        "Asignado por coordinador",
    ),
    (
        8,
        ("ong", "30-12345678-9"),
        80,
        OfferStatus.REJECTED,
        "rep_cruz_roja",
        "Fuera de ventana operativa",
    ),
]

# OfferVersion snapshots for trazabilidad demo.
# (offer_index_in_OFFERS, version_number, snapshot_dict, changed_by_username)
OFFER_VERSIONS: list[tuple[int, int, dict[str, Any], str]] = [
    (
        5,
        1,
        {"quantity_committed": 300, "notes": "Lote inicial", "status": "submitted", "version": 1},
        "rep_cruz_roja",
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
        "rep_cruz_roja",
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
        "rep_cruz_roja",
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
        "rep_cruz_roja",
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
            self.stdout.write(self.style.SUCCESS("RBAC groups ensured (idempotent)."))

            if options["reset"]:
                self._reset()

            municipalities = self._seed_municipalities()
            ongs = self._seed_ongs()
            users = self._seed_users(municipalities, ongs)
            self._seed_certifications(ongs)
            self._seed_inventory(ongs)
            consortiums = self._seed_consortiums(ongs)
            emergencies = self._seed_emergencies(users, municipalities)
            lots = self._seed_lots(emergencies)
            offers = self._seed_offers(lots, ongs, consortiums, users)
            self._seed_offer_versions(offers, users)
            self._seed_process_instances(emergencies)

        self._print_summary()

    # ---------- reset ----------
    def _reset(self):
        """Delete seed-owned rows in reverse FK order.

        Scope is restricted to natural keys defined above, so manually-created
        rows (e.g. a custom Emergency in /admin/) are NOT touched.
        """
        self.stdout.write(self.style.WARNING("--reset: wiping seed-owned data..."))

        emergency_zones = [e["zone"] for e in EMERGENCIES]
        ong_tax_ids = [o["tax_id"] for o in ONGS]
        consortium_names = [c["name"] for c in CONSORTIUMS]
        usernames = [u["username"] for u in DEMO_USERS]
        muni_names = [m["name"] for m in MUNICIPALITIES]

        ProcessInstance.objects.all().delete()
        OfferVersion.objects.filter(offer__lot__emergency__zone__in=emergency_zones).delete()
        Offer.objects.filter(lot__emergency__zone__in=emergency_zones).delete()
        Lot.objects.filter(emergency__zone__in=emergency_zones).delete()
        Emergency.objects.filter(zone__in=emergency_zones).delete()

        ConsortiumMember.objects.filter(consortium__name__in=consortium_names).delete()
        Consortium.objects.filter(name__in=consortium_names).delete()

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
                    "email": f"{spec['username']}@rescuesync.demo",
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
        for tax_id, cert_type, level, months in CERTIFICATIONS:
            obj, created = Certification.objects.get_or_create(
                ong=ongs[tax_id],
                certification_type=cert_type,
                defaults={
                    "level": level,
                    "valid_until": TODAY + dt.timedelta(days=30 * months),
                },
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

    def _seed_consortiums(self, ongs) -> dict[str, Consortium]:
        out: dict[str, Consortium] = {}
        for spec in CONSORTIUMS:
            consortium, created = Consortium.objects.get_or_create(
                name=spec["name"],
                defaults={"lead_ong": ongs[spec["lead_tax_id"]]},
            )
            self._log("Consortium", consortium, created)
            for member_tax_id, share in spec["members"]:
                cm, cm_created = ConsortiumMember.objects.get_or_create(
                    consortium=consortium,
                    ong=ongs[member_tax_id],
                    defaults={"share_percent": share},
                )
                self._log("ConsortiumMember", cm, cm_created)
            out[spec["name"]] = consortium
        return out

    def _seed_emergencies(self, users, municipalities) -> list[Emergency]:
        out: list[Emergency] = []
        for spec in EMERGENCIES:
            obj, created = Emergency.objects.get_or_create(
                zone=spec["zone"],
                operator=users[spec["operator_username"]],
                defaults={
                    "municipality": municipalities[spec["municipality_name"]],
                    "disaster_type": spec["disaster_type"],
                    "severity": spec["severity"],
                    "status": spec["status"],
                    "description": (
                        f"Emergencia de {spec['disaster_type']} ({spec['severity']}) "
                        f"en {spec['zone']}"
                    ),
                    "convocatoria_window_minutes": 60,
                },
            )
            out.append(obj)
            self._log("Emergency", obj, created)
        return out

    def _seed_lots(self, emergencies) -> list[Lot]:
        out: list[Lot] = []
        for em_idx, resource_type, qty, notes, is_support in LOTS:
            em = emergencies[em_idx]
            lot, created = Lot.objects.get_or_create(
                emergency=em,
                resource_type=resource_type,
                defaults={
                    "quantity_required": qty,
                    "notes": notes,
                    "is_support": is_support,
                },
            )
            out.append(lot)
            self._log("Lot", lot, created)
        return out

    def _seed_offers(self, lots, ongs, consortiums, users) -> list[Offer]:
        out: list[Offer] = []
        for lot_idx, (provider_kind, provider_key), qty, status, submitter, notes in OFFERS:
            lot = lots[lot_idx]
            ong = ongs[provider_key] if provider_kind == "ong" else None
            consortium = consortiums[provider_key] if provider_kind == "consortium" else None

            existing = Offer.objects.filter(
                lot=lot,
                ong=ong,
                consortium=consortium,
                quantity_committed=qty,
                status=status,
                submitted_by=users[submitter],
                notes=notes,
            ).first()
            if existing is not None:
                out.append(existing)
                self._log("Offer", existing, False)
                continue

            obj = Offer.objects.create(
                lot=lot,
                ong=ong,
                consortium=consortium,
                quantity_committed=qty,
                status=status,
                notes=notes,
                submitted_by=users[submitter],
                submitted_at=timezone.now() if status != OfferStatus.DRAFT else None,
            )
            out.append(obj)
            self._log("Offer", obj, True)
        return out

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
            ("Consortiums", Consortium.objects.all()),
            ("Emergencies", Emergency.objects.all()),
            ("Lots", Lot.objects.all()),
            ("Offers", Offer.objects.all()),
            ("OfferVersions", OfferVersion.objects.all()),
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
                    "Start Bonita and re-run `make seed --reset` to get status=started."
                )
            )
        self.stdout.write(self.style.SUCCESS("=" * 60))
