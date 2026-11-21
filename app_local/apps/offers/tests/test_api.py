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


def test_offer_serializer_shape(offer):
    data = OfferSerializer(offer).data
    assert set(data) == {
        "id",
        "lot",
        "emergency_id",
        "ong",
        "ong_name",
        "quantity_committed",
        "notes",
        "status",
        "version",
        "submitted_by",
        "submitted_at",
    }
    assert data["ong_name"] == "ONG Demo"
    assert data["emergency_id"] == offer.lot.emergency_id


def test_consolidated_serializer_shape(offer):
    data = ConsolidatedOfferSerializer(offer).data
    assert set(data) == {
        "id",
        "lot_id",
        "resource_type",
        "ong_id",
        "ong_name",
        "ong_tax_id",
        "partner_tax_ids",
        "quantity_committed",
        "version",
        "status",
    }
    assert data["resource_type"] == "agua"
    assert data["ong_id"] == offer.ong_id


def test_list_requires_authentication(offer):
    assert _api().get(OFFERS_URL).status_code in (401, 403)


def test_list_and_retrieve_for_authenticated_user(rep_ong, offer):
    client = _api(rep_ong)
    listing = client.get(OFFERS_URL)
    assert listing.status_code == 200
    detail = client.get(f"{OFFERS_URL}{offer.pk}/")
    assert detail.status_code == 200
    assert detail.json()["id"] == offer.pk


def test_post_for_foreign_ong_is_rejected_with_4xx(rep_ong, other_ong, lot):
    response = _api(rep_ong).post(
        OFFERS_URL,
        {"lot": lot.pk, "ong": other_ong.pk, "quantity_committed": 5},
        format="json",
    )
    assert 400 <= response.status_code < 500


def test_api_is_read_only(rep_ong, ong, lot):
    # Offers are created and versioned from the web form inside the offer window.
    response = _api(rep_ong).post(
        OFFERS_URL, {"lot": lot.pk, "ong": ong.pk, "quantity_committed": 5}, format="json"
    )
    assert response.status_code == 405


def test_ong_representative_only_sees_own_offers(rep_ong, offer, other_ong, make_user):
    from apps.offers.models import Offer

    other_rep = make_user("representante_ong", ong=other_ong)
    Offer.objects.create(lot=offer.lot, ong=other_ong, quantity_committed=3, submitted_by=other_rep)
    rows = _api(rep_ong).get(OFFERS_URL).json()
    rows = rows["results"] if isinstance(rows, dict) else rows
    assert [row["id"] for row in rows] == [offer.pk]


def test_operator_sees_offers_of_own_municipality_only(operador, offer, make_user, other_muni):
    other_operator = make_user("operador_municipal", municipality=other_muni)
    assert len(_api(operador).get(OFFERS_URL).json()) == 1
    assert _api(other_operator).get(OFFERS_URL).json() == []
