"""Emergency and Lot model behavior."""

import datetime

import pytest

from apps.emergencies.models import Emergency, EmergencyStatus, Lot
from apps.offers.models import Offer, OfferStatus

pytestmark = pytest.mark.django_db


def test_zone_with_locality(emergency):
    assert emergency.zone == "La Plata, Buenos Aires"


def test_zone_without_locality(make_emergency):
    assert make_emergency(locality=None).zone == "Sin zona"


def test_str_includes_severity_zone_and_municipality(emergency):
    assert str(emergency) == "[Alta] La Plata, Buenos Aires - Demo"


def test_str_without_locality(make_emergency):
    assert str(make_emergency(locality=None)) == "[Alta] Sin zona - Demo"


def test_get_absolute_url(emergency):
    assert emergency.get_absolute_url() == f"/emergencies/{emergency.pk}/"


def test_defaults(muni, operador, locality):
    emergency = Emergency.objects.create(
        municipality=muni,
        operator=operador,
        disaster_type="incendio",
        severity="low",
        locality=locality,
    )
    assert emergency.status == EmergencyStatus.REGISTERED
    assert emergency.convocatoria_window_minutes == 60
    assert emergency.created_at is not None


def test_emergencies_are_ordered_newest_first(make_emergency):
    first = make_emergency()
    second = make_emergency()
    # Both rows can share created_at within one clock tick (Windows); make the order explicit.
    Emergency.objects.filter(pk=second.pk).update(
        created_at=first.created_at + datetime.timedelta(seconds=1)
    )
    assert list(Emergency.objects.all()) == [second, first]


def test_lot_str(emergency):
    lot = Lot.objects.create(emergency=emergency, resource_type="agua", quantity_required=50)
    assert str(lot) == f"Agua potable (litros) x50 ({emergency})"


def test_lot_quantity_covered_is_zero_without_offers(lot):
    assert lot.quantity_covered == 0


def test_lot_quantity_covered_counts_only_validated_or_adjudicated(lot, ong, rep_ong):
    def make(status, qty):
        return Offer.objects.create(
            lot=lot, ong=ong, quantity_committed=qty, status=status, submitted_by=rep_ong
        )

    make(OfferStatus.VALIDATED, 10)
    make(OfferStatus.ADJUDICATED, 20)
    make(OfferStatus.DRAFT, 100)
    make(OfferStatus.SUBMITTED, 100)
    make(OfferStatus.REJECTED, 100)
    make(OfferStatus.WITHDRAWN, 100)
    assert lot.quantity_covered == 30


def test_deleting_emergency_cascades_to_lots(lot):
    lot.emergency.delete()
    assert not Lot.objects.exists()
