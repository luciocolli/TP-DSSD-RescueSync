"""Bonita callback endpoint and the case list view."""

import json
from pathlib import Path

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.bonita.models import ProcessInstance
from apps.emergencies.models import EmergencyStatus, Lot
from apps.offers.models import Offer, OfferStatus

pytestmark = pytest.mark.django_db

TOKEN = "test-internal-token"
NACIONAL_PAYLOAD = (
    Path(__file__).resolve().parents[4] / "app_sistema_nacional/apps/commitments/tests/payload.json"
)


@pytest.fixture(autouse=True)
def internal_token(settings):
    settings.BONITA_API_TOKEN = TOKEN


def _url(emergency_id):
    return reverse("api:bonita-emergency-offers", args=[emergency_id])


def _get(emergency_id, token=TOKEN):
    client = APIClient()
    headers = {"HTTP_X_INTERNAL_TOKEN": token} if token is not None else {}
    return client.get(_url(emergency_id), **headers)


# ---- OffersByEmergencyView ----


def test_valid_token_returns_payload(lot, ong, rep_ong):
    ong.tax_id = "30-11111111-1"
    ong.save()
    offer = Offer.objects.create(
        lot=lot, ong=ong, quantity_committed=30, status=OfferStatus.SUBMITTED, submitted_by=rep_ong
    )
    response = _get(lot.emergency_id)
    assert response.status_code == 200
    data = response.json()
    assert data["emergency_id"] == lot.emergency_id
    assert data["total_lots"] == 1
    assert data["status"] == EmergencyStatus.AWAITING_VALIDATION
    assert data["severity"] == lot.emergency.severity
    assert data["lots"] == [
        {"id": lot.pk, "resource_type": "agua", "quantity_required": lot.quantity_required}
    ]
    assert data["offers"] == [
        {
            "id": offer.pk,
            "lot_id": lot.pk,
            "resource_type": "agua",
            "ong_id": ong.pk,
            "ong_name": "ONG Demo",
            "ong_tax_id": "30-11111111-1",
            "partner_tax_ids": [],
            "quantity_committed": 30,
            "version": 1,
            "status": "submitted",
        }
    ]


def test_offers_from_all_lots_are_flattened(lot, ong, rep_ong):
    second_lot = Lot.objects.create(
        emergency=lot.emergency, resource_type="mantas", quantity_required=10
    )
    for target in (lot, second_lot):
        Offer.objects.create(
            lot=target,
            ong=ong,
            quantity_committed=1,
            status=OfferStatus.SUBMITTED,
            submitted_by=rep_ong,
        )
    data = _get(lot.emergency_id).json()
    assert data["total_lots"] == 2
    assert {row["lot_id"] for row in data["offers"]} == {lot.pk, second_lot.pk}


def test_drafts_and_withdrawn_are_excluded_by_default(lot, ong, rep_ong):
    for offer_status in (OfferStatus.DRAFT, OfferStatus.WITHDRAWN, OfferStatus.SUBMITTED):
        Offer.objects.create(
            lot=lot, ong=ong, quantity_committed=1, status=offer_status, submitted_by=rep_ong
        )
    data = _get(lot.emergency_id).json()
    assert [row["status"] for row in data["offers"]] == ["submitted"]


def test_zero_quantity_offers_are_excluded(lot, ong, rep_ong):
    Offer.objects.create(
        lot=lot, ong=ong, quantity_committed=0, status=OfferStatus.SUBMITTED, submitted_by=rep_ong
    )
    assert _get(lot.emergency_id).json()["offers"] == []


def test_zero_quantity_lots_and_their_offers_are_excluded(lot, ong, rep_ong):
    empty_lot = Lot.objects.create(
        emergency=lot.emergency, resource_type="mantas", quantity_required=0
    )
    Offer.objects.create(
        lot=empty_lot,
        ong=ong,
        quantity_committed=5,
        status=OfferStatus.SUBMITTED,
        submitted_by=rep_ong,
    )
    data = _get(lot.emergency_id).json()
    assert [row["id"] for row in data["lots"]] == [lot.pk]
    assert data["offers"] == []


def test_status_param_filters_offers(lot, ong, rep_ong):
    for offer_status in (OfferStatus.SUBMITTED, OfferStatus.ADJUDICATED):
        Offer.objects.create(
            lot=lot, ong=ong, quantity_committed=1, status=offer_status, submitted_by=rep_ong
        )
    response = APIClient().get(
        _url(lot.emergency_id), {"status": "adjudicated"}, HTTP_X_INTERNAL_TOKEN=TOKEN
    )
    assert response.status_code == 200
    assert [row["status"] for row in response.json()["offers"]] == ["adjudicated"]


def test_unknown_status_param_is_400_and_does_not_mutate(lot):
    response = APIClient().get(
        _url(lot.emergency_id), {"status": "bogus"}, HTTP_X_INTERNAL_TOKEN=TOKEN
    )
    assert response.status_code == 400
    lot.emergency.refresh_from_db()
    assert lot.emergency.status == EmergencyStatus.LOTS_PUBLISHED


def test_payload_covers_national_contract_keys(lot, ong, rep_ong):
    Offer.objects.create(
        lot=lot, ong=ong, quantity_committed=5, status=OfferStatus.SUBMITTED, submitted_by=rep_ong
    )
    expected = json.loads(NACIONAL_PAYLOAD.read_text())
    data = _get(lot.emergency_id).json()
    assert set(expected) <= set(data)
    assert set(expected["lots"][0]) <= set(data["lots"][0])
    # Offers no longer tag partner ONGs; the national API defaults partner_tax_ids to [].
    optional_offer_keys = {"partner_ongs", "partner_tax_ids"}
    assert set(expected["offers"][0]) - optional_offer_keys <= set(data["offers"][0])


def test_emergency_without_offers_returns_empty_list(lot):
    assert _get(lot.emergency_id).json()["offers"] == []


def test_lots_published_moves_to_awaiting_validation(lot):
    _get(lot.emergency_id)
    lot.emergency.refresh_from_db()
    assert lot.emergency.status == EmergencyStatus.AWAITING_VALIDATION


@pytest.mark.parametrize(
    "status",
    [
        EmergencyStatus.REGISTERED,
        EmergencyStatus.AWAITING_VALIDATION,
        EmergencyStatus.AWAITING_DECISION,
        EmergencyStatus.ADJUDICATED,
    ],
)
def test_other_statuses_are_left_untouched(make_emergency, status):
    emergency = make_emergency(status)
    assert _get(emergency.pk).json()["status"] == status
    emergency.refresh_from_db()
    assert emergency.status == status


@pytest.mark.parametrize("token", ["wrong", "", None])
def test_invalid_or_missing_token_is_403(lot, token):
    response = _get(lot.emergency_id, token=token)
    assert response.status_code == 403
    lot.emergency.refresh_from_db()
    assert lot.emergency.status == EmergencyStatus.LOTS_PUBLISHED


def test_unknown_emergency_is_404():
    assert _get(9999).status_code == 404


def test_unknown_emergency_with_bad_token_is_403_not_404():
    assert _get(9999, token="wrong").status_code == 403


@pytest.mark.xfail(
    strict=True,
    reason="BUG: GET /api/emergencies/<id>/offers/ mutates state "
    "(LOTS_PUBLISHED -> AWAITING_VALIDATION); a safe method must be side-effect free",
)
def test_get_has_no_side_effects(lot):
    _get(lot.emergency_id)
    lot.emergency.refresh_from_db()
    assert lot.emergency.status == EmergencyStatus.LOTS_PUBLISHED


# ---- case_list ----


@pytest.mark.parametrize("role_fixture", ["coordinador", "auditor"])
def test_case_list_allowed_roles(request, client_as, role_fixture, emergency):
    instance = ProcessInstance.objects.create(emergency=emergency, bonita_case_id="1")
    user = request.getfixturevalue(role_fixture)
    response = client_as(user).get(reverse("bonita:case_list"))
    assert response.status_code == 200
    assert list(response.context["cases"]) == [instance]


@pytest.mark.parametrize("role_fixture", ["operador", "rep_ong"])
def test_case_list_forbidden_roles(request, client_as, role_fixture):
    user = request.getfixturevalue(role_fixture)
    assert client_as(user).get(reverse("bonita:case_list")).status_code == 403


def test_case_list_redirects_anonymous(client):
    response = client.get(reverse("bonita:case_list"))
    assert response.status_code == 302
    assert response.url.startswith(reverse("accounts:login"))
