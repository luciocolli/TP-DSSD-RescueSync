"""Bonita reports the national commitment; a failure sends the emergency back to adjudication."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.bonita.services import UNKNOWN_SHORTFALL
from apps.emergencies.models import EmergencyStatus
from apps.offers.models import Notification, Offer, OfferStatus

pytestmark = pytest.mark.django_db

TOKEN = "test-internal-token"


@pytest.fixture(autouse=True)
def internal_token(settings):
    settings.BONITA_API_TOKEN = TOKEN


@pytest.fixture
def adjudicated(offer, other_ong, make_user):
    """Adjudicated emergency: one adjudicated primary offer, one support offer left out at
    adjudication and one offer the national validation did not enable."""
    emergency = offer.lot.emergency
    emergency.status = EmergencyStatus.ADJUDICATED
    emergency.save()
    offer.status, offer.assignment, offer.quantity_enabled = "adjudicated", "primary", 10
    offer.save()
    rep = make_user("representante_ong", ong=other_ong)
    left_out = Offer.objects.create(
        lot=offer.lot,
        ong=other_ong,
        quantity_committed=5,
        status=OfferStatus.REJECTED,
        assignment="support",
        quantity_enabled=5,
        submitted_by=rep,
    )
    not_enabled = Offer.objects.create(
        lot=offer.lot,
        ong=other_ong,
        quantity_committed=3,
        status=OfferStatus.REJECTED,
        assignment="not_enabled",
        quantity_enabled=0,
        submitted_by=rep,
    )
    return emergency, offer, left_out, not_enabled


def _post(emergency_id, data, token=TOKEN):
    return APIClient().post(
        reverse("api:bonita-emergency-commitment", args=[emergency_id]),
        data,
        format="json",
        HTTP_X_INTERNAL_TOKEN=token,
    )


def _shortfall(offer, missing=3):
    return {
        "offer_id": offer.pk,
        "resource_type": "agua",
        "requested": offer.quantity_committed,
        "missing": missing,
    }


def test_shortage_sends_the_emergency_back_to_adjudication(adjudicated):
    emergency, offer, left_out, not_enabled = adjudicated
    shortfalls = [_shortfall(offer)]

    response = _post(emergency.pk, {"status_code": 409, "body": {"shortfalls": shortfalls}})

    assert response.status_code == 200
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.AWAITING_ADJUDICATION
    assert emergency.commitment_shortfalls == shortfalls
    statuses = {o.pk: o.status for o in Offer.objects.all()}
    assert statuses == {
        offer.pk: OfferStatus.VALIDATED,
        left_out.pk: OfferStatus.VALIDATED,
        not_enabled.pk: OfferStatus.REJECTED,
    }
    notice = Notification.objects.get()
    assert notice.ong == offer.ong
    assert f"#{offer.pk}" in notice.message and "stock suficiente" in notice.message


def test_reserved_resources_change_nothing_but_clear_the_shortage(adjudicated):
    emergency, offer, _, _ = adjudicated
    emergency.commitment_shortfalls = [_shortfall(offer)]
    emergency.save()

    response = _post(emergency.pk, {"status_code": 201, "body": {"created": 1}})

    assert response.status_code == 200
    emergency.refresh_from_db()
    assert (emergency.status, emergency.commitment_shortfalls) == (EmergencyStatus.ADJUDICATED, [])
    offer.refresh_from_db()
    assert offer.status == OfferStatus.ADJUDICATED
    assert not Notification.objects.exists()


def test_unknown_failure_stores_a_generic_shortage(adjudicated):
    emergency, _, _, _ = adjudicated
    _post(emergency.pk, {"status_code": None, "body": None})
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.AWAITING_ADJUDICATION
    assert emergency.commitment_shortfalls == [UNKNOWN_SHORTFALL]
    assert "no pudo reservar" in Notification.objects.get().message


def test_wrong_token_is_rejected(adjudicated):
    emergency, _, _, _ = adjudicated
    response = _post(emergency.pk, {"status_code": 409, "body": None}, token="nope")
    assert response.status_code == 403
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.ADJUDICATED


def test_not_adjudicated_emergency_is_left_alone(adjudicated):
    emergency, offer, _, _ = adjudicated
    emergency.status = EmergencyStatus.EXECUTING
    emergency.save()
    response = _post(emergency.pk, {"status_code": 409, "body": None})
    assert response.status_code == 409
    emergency.refresh_from_db()
    offer.refresh_from_db()
    assert (emergency.status, offer.status) == (EmergencyStatus.EXECUTING, "adjudicated")


def test_repeated_failure_is_idempotent(adjudicated):
    emergency, offer, _, _ = adjudicated
    data = {"status_code": 409, "body": {"shortfalls": [_shortfall(offer)]}}
    assert _post(emergency.pk, data).status_code == 200
    assert _post(emergency.pk, data).status_code == 409
    assert Notification.objects.count() == 1


def test_reserved_resources_store_the_national_split(adjudicated):
    emergency, offer, _, _ = adjudicated
    split = [{"offer_id": offer.pk, "ong_tax_id": "A", "resource_type": "agua", "quantity": 10}]

    _post(emergency.pk, {"status_code": 201, "body": {"commitments": split}})
    # A retried commit creates nothing new and must not wipe the stored split.
    _post(emergency.pk, {"status_code": 200, "body": {"commitments": []}})

    emergency.refresh_from_db()
    assert emergency.national_commitments == split
