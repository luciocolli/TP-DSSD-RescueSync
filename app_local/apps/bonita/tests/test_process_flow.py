"""Process flow after the timer: task execution, case variables and the validation callback."""

import json
from unittest.mock import MagicMock, patch

import httpx
import pytest
from rest_framework.test import APIClient

from apps.bonita import services
from apps.bonita.client import BonitaError
from apps.bonita.models import ProcessInstance
from apps.emergencies.models import EmergencyStatus
from apps.offers.models import Offer, OfferStatus

pytestmark = pytest.mark.django_db

TARGET = "apps.bonita.services.BonitaClient"
TOKEN = "test-internal-token"


@pytest.fixture
def bonita():
    inner = MagicMock()
    cls = MagicMock()
    cls.return_value.__enter__.return_value = inner
    with patch(TARGET, cls):
        yield cls, inner


# ---- complete_task ----


def test_complete_task_without_case_does_nothing(bonita, emergency):
    cls, _ = bonita
    assert services.complete_task(emergency, services.TASK_DECIDE) is False
    cls.assert_not_called()


def test_complete_task_claims_and_executes_with_contract(bonita, emergency):
    ProcessInstance.objects.create(emergency=emergency, bonita_case_id="100")
    cls, inner = bonita
    inner.get_task_for_case_with_retries.return_value = "55"
    inner.get_current_user_id.return_value = "7"

    ok = services.complete_task(
        emergency, services.TASK_DECIDE, {"inputDecision": "reabrir"}, username="u", password="p"
    )

    assert ok is True
    cls.assert_called_once_with(username="u", password="p")
    inner.get_task_for_case_with_retries.assert_called_once_with("100", services.TASK_DECIDE)
    inner.assign_task.assert_called_once_with("55", "7")
    inner.execute_task.assert_called_once_with("55", {"inputDecision": "reabrir"})


@pytest.mark.parametrize("error", [BonitaError("no task"), httpx.ConnectError("down")])
def test_complete_task_records_error(bonita, emergency, error):
    instance = ProcessInstance.objects.create(emergency=emergency, bonita_case_id="100")
    _, inner = bonita
    inner.get_task_for_case_with_retries.side_effect = error

    assert services.complete_task(emergency, services.TASK_MONITOR) is False
    instance.refresh_from_db()
    assert instance.status == "error"
    assert services.TASK_MONITOR in instance.last_error


def test_read_case_variable(bonita, emergency):
    ProcessInstance.objects.create(emergency=emergency, bonita_case_id="100")
    _, inner = bonita
    inner.get_case_variable.return_value = "201"
    assert services.read_case_variable(emergency, "codigo_compromiso") == "201"
    inner.get_case_variable.assert_called_once_with("100", "codigo_compromiso")


def test_read_case_variable_swallows_errors(bonita, emergency):
    ProcessInstance.objects.create(emergency=emergency, bonita_case_id="100")
    _, inner = bonita
    inner.get_case_variable.side_effect = BonitaError("boom")
    assert services.read_case_variable(emergency, "x") is None


# ---- client ----


def test_client_case_variable_and_archived_nodes(bonita_transport):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/loginservice"):
            return httpx.Response(204, headers={"Set-Cookie": "X-Bonita-API-Token=t; Path=/"})
        if request.url.path.endswith("/caseVariable/9/missing"):
            return httpx.Response(404)
        if "/caseVariable/9/" in request.url.path:
            return httpx.Response(200, json={"value": "409"})
        if request.url.path.endswith("/archivedFlowNode"):
            assert request.url.params["c"] == "1000"
            return httpx.Response(200, json=[{"name": "Validacion Externa"}])
        return httpx.Response(500)

    client = bonita_transport(handler)
    assert client.get_case_variable("9", "codigo_compromiso") == "409"
    assert client.get_case_variable("9", "missing") is None
    assert client.get_archived_flow_nodes() == [{"name": "Validacion Externa"}]


# ---- consolidated payload ----


def test_consolidated_payload_filters_by_status(offer):
    adjudicated = Offer.objects.create(
        lot=offer.lot,
        ong=offer.ong,
        quantity_committed=4,
        status=OfferStatus.ADJUDICATED,
        submitted_by=offer.submitted_by,
    )
    payload = services.consolidated_payload(offer.lot.emergency, OfferStatus.ADJUDICATED)
    assert [o["id"] for o in payload["offers"]] == [adjudicated.pk]
    assert payload["lots"] == [
        {"id": offer.lot.pk, "resource_type": "agua", "quantity_required": 100}
    ]
    json.dumps(payload)  # goes to Bonita as a contract input


# ---- POST /api/emergencies/<id>/validation/ ----


@pytest.fixture
def api(settings):
    settings.BONITA_API_TOKEN = TOKEN
    client = APIClient()
    client.credentials(HTTP_X_INTERNAL_TOKEN=TOKEN)
    return client


def _url(emergency_id):
    return f"/api/emergencies/{emergency_id}/validation/"


def _result(offers, covered):
    return {
        "emergency_id": 1,
        "severity": "high",
        "all_lots_covered": covered,
        "lots": [],
        "offers": [
            {
                "offer_id": o.pk,
                "lot_id": o.lot_id,
                "assignment": assignment,
                "quantity_enabled": enabled,
                "reasons": ["motivo"],
            }
            for o, assignment, enabled in offers
        ],
    }


@pytest.fixture
def closed_window(offer, ong, other_ong, make_user):
    emergency = offer.lot.emergency
    emergency.status = EmergencyStatus.AWAITING_VALIDATION
    emergency.save()
    rep = make_user("representante_ong", ong=other_ong)
    second = Offer.objects.create(
        lot=offer.lot,
        ong=other_ong,
        quantity_committed=5,
        status=OfferStatus.SUBMITTED,
        submitted_by=rep,
    )
    return emergency, offer, second


def test_validation_requires_token(closed_window):
    emergency, _, _ = closed_window
    assert APIClient().post(_url(emergency.pk), {}, format="json").status_code == 403


def test_validation_marks_offers_and_routes_to_decision(api, closed_window):
    emergency, first, second = closed_window
    body = _result([(first, "support", 10), (second, "not_enabled", 0)], covered=False)

    response = api.post(_url(emergency.pk), body, format="json")

    assert response.status_code == 200
    assert response.json() == {
        "emergency_id": emergency.pk,
        "status": "awaiting_decision",
        "updated_offers": 2,
    }
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.status, first.assignment, first.quantity_enabled) == ("validated", "support", 10)
    assert first.validation_reasons == ["motivo"]
    assert (second.status, second.assignment) == ("rejected", "not_enabled")


def test_validation_with_full_coverage_routes_to_adjudication(api, closed_window):
    emergency, first, second = closed_window
    body = _result([(first, "primary", 10), (second, "primary", 5)], covered=True)
    api.post(_url(emergency.pk), body, format="json")
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.AWAITING_ADJUDICATION


def test_validation_is_idempotent_and_skips_withdrawn(api, closed_window):
    emergency, first, second = closed_window
    second.status = OfferStatus.WITHDRAWN
    second.save()
    body = _result([(first, "primary", 10), (second, "primary", 5)], covered=True)
    assert api.post(_url(emergency.pk), body, format="json").json()["updated_offers"] == 1
    assert api.post(_url(emergency.pk), body, format="json").status_code == 200
    second.refresh_from_db()
    assert second.status == OfferStatus.WITHDRAWN


def test_validation_rejected_while_window_is_open(api, offer):
    body = _result([(offer, "primary", 10)], covered=True)
    response = api.post(_url(offer.lot.emergency_id), body, format="json")
    assert response.status_code == 409


def test_validation_rejects_unknown_assignment(api, closed_window):
    emergency, first, _ = closed_window
    body = _result([(first, "maybe", 10)], covered=True)
    assert api.post(_url(emergency.pk), body, format="json").status_code == 400
