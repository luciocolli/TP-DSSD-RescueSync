"""Bonita callback endpoint and the case list view."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.bonita.models import ProcessInstance
from apps.emergencies.models import EmergencyStatus, Lot
from apps.offers.models import Offer, OfferStatus

pytestmark = pytest.mark.django_db

TOKEN = "test-internal-token"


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


def test_valid_token_returns_payload(lot, ong, rep_ong, other_ong):
    offer = Offer.objects.create(
        lot=lot, ong=ong, quantity_committed=30, status=OfferStatus.SUBMITTED, submitted_by=rep_ong
    )
    offer.partner_ongs.add(other_ong)
    response = _get(lot.emergency_id)
    assert response.status_code == 200
    data = response.json()
    assert data["emergency_id"] == lot.emergency_id
    assert data["total_lots"] == 1
    assert data["status"] == EmergencyStatus.AWAITING_VALIDATION
    assert data["offers"] == [
        {
            "id": offer.pk,
            "lot_id": lot.pk,
            "resource_type": "agua",
            "ong_id": ong.pk,
            "ong_name": "ONG Demo",
            "partner_ongs": ["ONG Otra"],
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
        Offer.objects.create(lot=target, ong=ong, quantity_committed=1, submitted_by=rep_ong)
    data = _get(lot.emergency_id).json()
    assert data["total_lots"] == 2
    assert {row["lot_id"] for row in data["offers"]} == {lot.pk, second_lot.pk}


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
