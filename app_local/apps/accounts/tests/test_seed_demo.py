"""seed_demo command: completeness, idempotency and --reset scope."""

from unittest.mock import patch

import pytest
from django.core.management import call_command

from apps.accounts.models import Municipality, User
from apps.accounts.rbac import ROLE_ONG
from apps.bonita.models import ProcessInstance
from apps.emergencies.models import Emergency, Lot
from apps.offers.models import Offer, OfferVersion
from apps.organizations.models import ONG, Certification, InventoryItem

pytestmark = pytest.mark.django_db

SEED_START = "apps.accounts.management.commands.seed_demo.start_emergency_process"


def _fake_start(emergency, username=None, password=None):
    """Stand-in for the Bonita call: creates the mirror row without any HTTP."""
    instance, _ = ProcessInstance.objects.get_or_create(emergency=emergency)
    return instance


@pytest.fixture
def seed():
    def _run(*args):
        with patch(SEED_START, side_effect=_fake_start):
            call_command("seed_demo", *args, stdout=_Sink())

    return _run


class _Sink:
    def write(self, *_args, **_kwargs):
        pass

    def flush(self):
        pass


def _counts():
    return {
        "municipalities": Municipality.objects.count(),
        "ongs": ONG.objects.count(),
        "users": User.objects.count(),
        "certifications": Certification.objects.count(),
        "inventory": InventoryItem.objects.count(),
        "emergencies": Emergency.objects.count(),
        "lots": Lot.objects.count(),
        "offers": Offer.objects.count(),
        "versions": OfferVersion.objects.count(),
        "instances": ProcessInstance.objects.count(),
    }


def test_seed_populates_every_entity(seed):
    seed()
    counts = _counts()
    assert all(value > 0 for value in counts.values()), counts


def test_seed_creates_one_process_instance_per_emergency(seed):
    seed()
    assert ProcessInstance.objects.count() == Emergency.objects.count()


def test_seed_is_idempotent(seed):
    seed()
    first = _counts()
    seed()
    assert _counts() == first


def test_every_seeded_representative_has_an_ong(seed):
    seed()
    reps = User.objects.filter(role=ROLE_ONG)
    assert reps.exists()
    assert not reps.filter(ong__isnull=True).exists()
    assert reps.values("ong").distinct().count() == reps.count()


def test_seed_loads_georef_when_localities_are_missing(seed):
    from apps.geo.models import Locality

    assert not Locality.objects.exists()
    seed()
    assert Locality.objects.exists()


def test_reset_deletes_only_seed_owned_rows(seed, make_user, muni):
    seed()
    seeded = _counts()
    survivor = make_user("auditor", username="not_in_seed")
    custom_ong = ONG.objects.create(name="Custom ONG", tax_id="99-99999999-9")

    seed("--reset")

    assert User.objects.filter(pk=survivor.pk).exists()
    assert ONG.objects.filter(pk=custom_ong.pk).exists()
    assert Municipality.objects.filter(pk=muni.pk).exists()
    # Seed rows were regenerated, not duplicated.
    after = _counts()
    assert after["users"] == seeded["users"] + 1
    assert after["ongs"] == seeded["ongs"] + 1
    assert after["emergencies"] == seeded["emergencies"]
    assert after["offers"] == seeded["offers"]


def test_seed_covers_every_process_stage(seed):
    from apps.emergencies.models import EmergencyStatus
    from apps.offers.models import Notification

    seed()
    statuses = set(Emergency.objects.values_list("status", flat=True))
    assert statuses == set(EmergencyStatus.values)
    assert Notification.objects.exists()
    assert Offer.objects.filter(assignment="support").exists()
    assert Offer.objects.filter(finished_at__isnull=False).exists()
