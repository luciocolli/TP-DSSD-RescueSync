"""Offer serializers and OfferViewSet."""

import pytest
from rest_framework.test import APIClient

from apps.offers.api import ConsolidatedOfferSerializer, OfferSerializer

pytestmark = pytest.mark.django_db

OFFERS_URL = "/api/offers/"


def _api(user=None):
    client = APIClient()
    client.raise_request_exception = False
    if user is not None:
        client.force_authenticate(user=user)
    return client


def test_offer_serializer_shape_and_partner_names(offer, other_ong):
    offer.partner_ongs.add(other_ong)
    data = OfferSerializer(offer).data
    assert set(data) == {
        "id",
        "lot",
        "emergency_id",
        "ong",
        "ong_name",
        "partner_ongs",
        "quantity_committed",
        "notes",
        "status",
        "version",
        "submitted_by",
        "submitted_at",
    }
    assert data["ong_name"] == "ONG Demo"
    assert data["partner_ongs"] == ["ONG Otra"]
    assert data["emergency_id"] == offer.lot.emergency_id


def test_consolidated_serializer_shape(offer, other_ong):
    offer.partner_ongs.add(other_ong)
    data = ConsolidatedOfferSerializer(offer).data
    assert set(data) == {
        "id",
        "lot_id",
        "resource_type",
        "ong_id",
        "ong_name",
        "ong_tax_id",
        "partner_ongs",
        "partner_tax_ids",
        "quantity_committed",
        "version",
        "status",
    }
    assert data["resource_type"] == "agua"
    assert data["ong_id"] == offer.ong_id
    assert data["partner_ongs"] == ["ONG Otra"]


def test_list_requires_authentication(offer):
    assert _api().get(OFFERS_URL).status_code in (401, 403)


def test_list_and_retrieve_for_authenticated_user(rep_ong, offer):
    client = _api(rep_ong)
    listing = client.get(OFFERS_URL)
    assert listing.status_code == 200
    detail = client.get(f"{OFFERS_URL}{offer.pk}/")
    assert detail.status_code == 200
    assert detail.json()["id"] == offer.pk


@pytest.mark.xfail(
    strict=True,
    reason="BUG: OfferViewSet lets any user create an offer for an ONG that is not theirs "
    "(and submitted_by is never set, so POST fails with 500)",
)
def test_post_for_foreign_ong_is_rejected_with_4xx(rep_ong, other_ong, lot):
    response = _api(rep_ong).post(
        OFFERS_URL,
        {"lot": lot.pk, "ong": other_ong.pk, "quantity_committed": 5},
        format="json",
    )
    assert 400 <= response.status_code < 500


@pytest.mark.xfail(
    strict=True,
    reason="BUG: OfferViewSet.create never sets submitted_by (read-only field), "
    "so a valid POST fails with IntegrityError (500)",
)
def test_post_for_own_ong_creates_offer_owned_by_user(rep_ong, ong, lot):
    response = _api(rep_ong).post(
        OFFERS_URL,
        {"lot": lot.pk, "ong": ong.pk, "quantity_committed": 5},
        format="json",
    )
    assert response.status_code == 201
    assert response.json()["submitted_by"] == rep_ong.pk
