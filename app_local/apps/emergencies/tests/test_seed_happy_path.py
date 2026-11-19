"""seed_happy_path: clean slate plus one emergency the national validation fully covers."""

import io
from unittest.mock import patch

import pytest
from django.core.management import call_command

from apps.accounts.management.commands.seed_demo import CERTIFICATIONS, INVENTORY
from apps.bonita.models import ProcessInstance
from apps.bonita.services import TASK_LOTS
from apps.emergencies.models import Emergency, EmergencyStatus
from apps.offers.models import Offer, OfferStatus
from apps.organizations.models import Certification, InventoryItem

pytestmark = pytest.mark.django_db

COMMAND = "apps.emergencies.management.commands.seed_happy_path"


def _fake_start(emergency, username=None, password=None):
    instance, _ = ProcessInstance.objects.get_or_create(emergency=emergency)
    instance.status, instance.bonita_case_id = "started", "77"
    instance.save()
    return instance


@pytest.fixture
def demo():
    with patch(
        "apps.accounts.management.commands.seed_demo.start_emergency_process",
        side_effect=_fake_start,
    ):
        call_command("seed_demo", stdout=io.StringIO())


def test_happy_path_replaces_every_emergency(demo):
    old_ids = set(Emergency.objects.values_list("pk", flat=True))
    InventoryItem.objects.update(available_quantity=1)
    Certification.objects.update(level="basic")

    call_command("seed_happy_path", "--no-bonita", "--window", "3", stdout=io.StringIO())

    emergency = Emergency.objects.get()
    assert emergency.pk > max(old_ids)  # sequences are not reset
    assert (emergency.status, emergency.severity, emergency.convocatoria_window_minutes) == (
        EmergencyStatus.LOTS_PUBLISHED,
        "high",
        3,
    )
    assert emergency.municipality == emergency.operator.municipality
    lots = {lot.resource_type: lot.quantity_required for lot in emergency.lots.all()}
    assert lots == {"alimentos": 1000, "agua": 3000, "medicos": 15}
    offers = Offer.objects.select_related("ong", "submitted_by")
    assert {(o.ong.tax_id, o.lot.resource_type, o.quantity_committed) for o in offers} == {
        ("30-23456789-0", "alimentos", 1000),
        ("30-23456789-0", "agua", 2000),
        ("30-12345678-9", "agua", 1000),
        ("30-34567890-1", "medicos", 15),
    }
    assert all(o.status == OfferStatus.SUBMITTED and o.submitted_by.ong == o.ong for o in offers)
    assert {
        (i.ong.tax_id, i.resource_type, i.available_quantity) for i in InventoryItem.objects.all()
    } == set(INVENTORY)
    assert {(c.ong.tax_id, c.level) for c in Certification.objects.all()} == {
        (t, level) for t, _, level in CERTIFICATIONS
    }
    assert Certification.objects.count() == len(CERTIFICATIONS)


def test_happy_path_publishes_in_bonita_with_each_role(demo):
    with (
        patch(f"{COMMAND}.start_emergency_process", side_effect=_fake_start) as start,
        patch(f"{COMMAND}.complete_task", return_value=True) as complete,
    ):
        call_command("seed_happy_path", stdout=io.StringIO())
    emergency = Emergency.objects.get()
    assert start.call_args.kwargs["username"] == "operador.municipal"
    assert complete.call_args.args == (emergency, TASK_LOTS)
    assert complete.call_args.kwargs["username"] == "coordinador.regional"
