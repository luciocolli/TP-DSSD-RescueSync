"""Coordinator decision, operator adjudication, execution start and monitoring."""

import json
from unittest.mock import patch

import pytest
from django.urls import reverse

from apps.bonita.services import TASK_ADJUDICATE, TASK_DECIDE, TASK_LOTS, TASK_MONITOR
from apps.emergencies.models import EmergencyStatus
from apps.emergencies.views import commit_label
from apps.offers.models import Notification, Offer, OfferStatus

pytestmark = pytest.mark.django_db


@pytest.fixture
def complete_task():
    with patch("apps.emergencies.views.complete_task", return_value=True) as mock:
        yield mock


@pytest.fixture
def validated(offer, other_ong, make_user):
    """Emergency after the validation: one primary offer and one support offer."""
    emergency = offer.lot.emergency
    offer.status, offer.assignment, offer.quantity_enabled = "validated", "primary", 10
    offer.save()
    rep = make_user("representante_ong", ong=other_ong)
    support = Offer.objects.create(
        lot=offer.lot,
        ong=other_ong,
        quantity_committed=5,
        status=OfferStatus.VALIDATED,
        assignment="support",
        quantity_enabled=5,
        submitted_by=rep,
    )
    return emergency, offer, support


def _set_status(emergency, status):
    emergency.status = status
    emergency.save()


# ---- decide ----


def test_decide_shows_lot_coverage(client_as, coordinador, validated):
    emergency, _, _ = validated
    _set_status(emergency, EmergencyStatus.AWAITING_DECISION)
    response = client_as(coordinador).get(reverse("emergencies:decide", args=[emergency.pk]))
    assert response.status_code == 200
    lot = response.context["lots"][0]
    assert (lot.quantity_enabled, lot.has_primary, lot.is_covered) == (15, True, False)


def test_decide_redirects_when_not_awaiting(client_as, coordinador, validated, complete_task):
    emergency, _, _ = validated
    response = client_as(coordinador).post(
        reverse("emergencies:decide", args=[emergency.pk]), {"decision": "coberturaParcial"}
    )
    assert response.status_code == 302
    complete_task.assert_not_called()


def test_decide_partial_coverage_goes_to_adjudication(
    client_as, coordinador, validated, complete_task
):
    emergency, _, _ = validated
    _set_status(emergency, EmergencyStatus.AWAITING_DECISION)
    client_as(coordinador).post(
        reverse("emergencies:decide", args=[emergency.pk]), {"decision": "coberturaParcial"}
    )
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.AWAITING_ADJUDICATION
    complete_task.assert_called_once_with(
        emergency, TASK_DECIDE, {"inputDecision": "coberturaParcial"}, username=None, password=None
    )


def test_decide_reopen_publishes_again_and_resets_offers(
    client_as, coordinador, validated, complete_task
):
    emergency, offer, support = validated
    _set_status(emergency, EmergencyStatus.AWAITING_DECISION)
    client_as(coordinador).post(
        reverse("emergencies:decide", args=[emergency.pk]), {"decision": "reabrir"}
    )
    emergency.refresh_from_db()
    offer.refresh_from_db()
    assert emergency.status == EmergencyStatus.LOTS_PUBLISHED
    assert (offer.status, offer.assignment, offer.quantity_enabled) == ("submitted", "", None)
    assert [c.args[1] for c in complete_task.call_args_list] == [TASK_DECIDE, TASK_LOTS]


def test_decide_reformulate_sends_coordinator_to_lots(
    client_as, coordinador, validated, complete_task
):
    emergency, offer, _ = validated
    _set_status(emergency, EmergencyStatus.AWAITING_DECISION)
    response = client_as(coordinador).post(
        reverse("emergencies:decide", args=[emergency.pk]), {"decision": "reformular"}
    )
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.REGISTERED
    assert response.url == reverse("emergencies:lot_create", args=[emergency.pk])
    assert complete_task.call_count == 1
    assert not emergency.lots.exists()
    assert not type(offer).objects.filter(pk=offer.pk).exists()


def test_decide_form_offers_the_three_courses(client_as, coordinador, validated):
    emergency, _, _ = validated
    _set_status(emergency, EmergencyStatus.AWAITING_DECISION)
    response = client_as(coordinador).get(reverse("emergencies:decide", args=[emergency.pk]))
    assert response.status_code == 200
    for value in ("reabrir", "reformular", "coberturaParcial"):
        assert f'value="{value}"' in response.content.decode()


def test_decide_rejects_unknown_decision(client_as, coordinador, validated, complete_task):
    emergency, _, _ = validated
    _set_status(emergency, EmergencyStatus.AWAITING_DECISION)
    client_as(coordinador).post(
        reverse("emergencies:decide", args=[emergency.pk]), {"decision": "x"}
    )
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.AWAITING_DECISION
    complete_task.assert_not_called()


def test_decide_only_for_coordinator(client_as, operador, validated):
    emergency, _, _ = validated
    response = client_as(operador).get(reverse("emergencies:decide", args=[emergency.pk]))
    assert response.status_code == 403


# ---- adjudicate ----


def test_adjudicate_lists_only_validated_offers(client_as, operador, validated, ong, rep_ong):
    emergency, offer, support = validated
    Offer.objects.create(
        lot=offer.lot,
        ong=ong,
        quantity_committed=1,
        status=OfferStatus.REJECTED,
        submitted_by=rep_ong,
    )
    _set_status(emergency, EmergencyStatus.AWAITING_ADJUDICATION)
    response = client_as(operador).get(reverse("emergencies:adjudicate", args=[emergency.pk]))
    assert {o.pk for o in response.context["offers"]} == {offer.pk, support.pk}


def test_adjudicate_marks_offers_notifies_and_sends_payload(
    client_as, operador, validated, complete_task
):
    emergency, offer, support = validated
    _set_status(emergency, EmergencyStatus.AWAITING_ADJUDICATION)

    client_as(operador).post(
        reverse("emergencies:adjudicate", args=[emergency.pk]), {"offers": [str(offer.pk)]}
    )

    emergency.refresh_from_db()
    offer.refresh_from_db()
    support.refresh_from_db()
    assert emergency.status == EmergencyStatus.ADJUDICATED
    assert offer.status == OfferStatus.ADJUDICATED
    assert support.status == OfferStatus.REJECTED
    notices = {n.ong_id: n.selected for n in Notification.objects.filter(emergency=emergency)}
    assert notices == {offer.ong_id: True, support.ong_id: False}
    task_emergency, task_name, contract = complete_task.call_args.args
    assert task_name == TASK_ADJUDICATE
    payload = json.loads(contract["ofertasAdjudicadasInput"])
    assert [o["id"] for o in payload["offers"]] == [offer.pk]


def test_adjudicate_requires_a_selection(client_as, operador, validated, complete_task):
    emergency, _, _ = validated
    _set_status(emergency, EmergencyStatus.AWAITING_ADJUDICATION)
    client_as(operador).post(reverse("emergencies:adjudicate", args=[emergency.pk]), {})
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.AWAITING_ADJUDICATION
    complete_task.assert_not_called()


def test_adjudicate_requires_one_offer_per_lot(
    client_as, operador, validated, rep_ong, complete_task
):
    emergency, offer, support = validated
    water = offer.lot.__class__.objects.create(
        emergency=emergency, resource_type="agua", quantity_required=100
    )
    water_offer = Offer.objects.create(
        lot=water,
        ong=offer.ong,
        quantity_committed=100,
        status=OfferStatus.VALIDATED,
        assignment="primary",
        quantity_enabled=100,
        submitted_by=rep_ong,
    )
    _set_status(emergency, EmergencyStatus.AWAITING_ADJUDICATION)
    url = reverse("emergencies:adjudicate", args=[emergency.pk])

    client_as(operador).post(url, {"offers": [str(offer.pk)]})
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.AWAITING_ADJUDICATION
    complete_task.assert_not_called()

    client_as(operador).post(url, {"offers": [str(offer.pk), str(water_offer.pk)]})
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.ADJUDICATED


# ---- adjudicate again after the national commitment failed ----


def _shortfall(offer, missing=3):
    return {
        "offer_id": offer.pk,
        "resource_type": offer.lot.resource_type,
        "requested": offer.quantity_committed,
        "missing": missing,
    }


@pytest.fixture
def second_lot(validated, rep_ong):
    """Another lot of the same emergency with one validated offer."""
    emergency, offer, _ = validated
    lot = offer.lot.__class__.objects.create(
        emergency=emergency, resource_type="mantas", quantity_required=50
    )
    return Offer.objects.create(
        lot=lot,
        ong=offer.ong,
        quantity_committed=50,
        status=OfferStatus.VALIDATED,
        assignment="primary",
        quantity_enabled=50,
        submitted_by=rep_ong,
    )


def test_adjudicate_shows_what_the_national_system_could_not_reserve(
    client_as, operador, validated
):
    emergency, offer, _ = validated
    emergency.commitment_shortfalls = [_shortfall(offer)]
    _set_status(emergency, EmergencyStatus.AWAITING_ADJUDICATION)
    page = client_as(operador).get(reverse("emergencies:adjudicate", args=[emergency.pk]))
    html = page.content.decode()
    assert f"{offer.ong.name}, Agua potable (litros): faltan 3 de 10" in html
    assert "Sin stock suficiente" in html
    detail = client_as(operador).get(emergency.get_absolute_url()).content.decode()
    assert "tiene que volver a adjudicar" in detail


def test_fully_short_lot_may_be_left_out(client_as, operador, validated, second_lot, complete_task):
    emergency, offer, support = validated
    emergency.commitment_shortfalls = [_shortfall(offer), _shortfall(support, 1)]
    _set_status(emergency, EmergencyStatus.AWAITING_ADJUDICATION)

    client_as(operador).post(
        reverse("emergencies:adjudicate", args=[emergency.pk]), {"offers": [str(second_lot.pk)]}
    )

    emergency.refresh_from_db()
    assert (emergency.status, emergency.commitment_shortfalls) == (
        EmergencyStatus.ADJUDICATED,
        [],
    )
    payload = json.loads(complete_task.call_args.args[2]["ofertasAdjudicadasInput"])
    assert [o["id"] for o in payload["offers"]] == [second_lot.pk]


def test_partly_short_lot_still_needs_an_offer(
    client_as, operador, validated, second_lot, complete_task
):
    emergency, offer, _ = validated
    emergency.commitment_shortfalls = [_shortfall(offer)]
    _set_status(emergency, EmergencyStatus.AWAITING_ADJUDICATION)

    client_as(operador).post(
        reverse("emergencies:adjudicate", args=[emergency.pk]), {"offers": [str(second_lot.pk)]}
    )

    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.AWAITING_ADJUDICATION
    complete_task.assert_not_called()


def test_list_flags_pending_adjudication_and_is_not_cached(client_as, operador, validated):
    emergency, _, _ = validated
    _set_status(emergency, EmergencyStatus.AWAITING_ADJUDICATION)
    response = client_as(operador).get(reverse("emergencies:list"))
    assert "Pendiente: adjudicar ofertas" in response.content.decode()
    assert "no-cache" in response["Cache-Control"]


def test_adjudicate_hidden_from_other_municipality(client_as, make_user, other_muni, validated):
    emergency, _, _ = validated
    _set_status(emergency, EmergencyStatus.AWAITING_ADJUDICATION)
    stranger = make_user("operador_municipal", municipality=other_muni)
    response = client_as(stranger).get(reverse("emergencies:adjudicate", args=[emergency.pk]))
    assert response.status_code == 404


# ---- execution ----


def test_start_execution(client_as, coordinador, validated, complete_task):
    emergency, _, _ = validated
    _set_status(emergency, EmergencyStatus.ADJUDICATED)
    response = client_as(coordinador).post(
        reverse("emergencies:start_execution", args=[emergency.pk])
    )
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.EXECUTING
    assert response.url == reverse("emergencies:monitor")
    assert complete_task.call_args.args[1] == TASK_MONITOR


def test_start_execution_requires_adjudicated(client_as, coordinador, validated, complete_task):
    emergency, _, _ = validated
    client_as(coordinador).post(reverse("emergencies:start_execution", args=[emergency.pk]))
    complete_task.assert_not_called()


def test_monitor_shows_progress_per_ong(client_as, auditor, validated):
    emergency, offer, support = validated
    _set_status(emergency, EmergencyStatus.EXECUTING)
    Offer.objects.filter(pk__in=[offer.pk, support.pk]).update(status=OfferStatus.ADJUDICATED)
    with patch("apps.emergencies.views.read_case_variable", return_value="201"):
        response = client_as(auditor).get(reverse("emergencies:monitor"))
    (row,) = response.context["rows"]
    assert row["commit_label"] == "Recursos reservados en el Sistema Nacional"
    assert not row["no_stock"]
    assert "HTTP" not in response.content.decode()
    assert len(row["ongs"]) == 2
    assert row["finished_count"] == 0


@pytest.mark.parametrize(
    "code,label",
    [
        (None, ""),
        ("", ""),
        ("200", "Recursos reservados en el Sistema Nacional"),
        ("201", "Recursos reservados en el Sistema Nacional"),
        ("409", "El Sistema Nacional no tiene stock suficiente"),
        ("500", "Reserva de recursos pendiente"),
    ],
)
def test_commit_label(code, label):
    assert commit_label(code) == label


def test_monitor_flags_missing_stock_without_technical_text(client_as, auditor, validated):
    emergency, offer, _ = validated
    _set_status(emergency, EmergencyStatus.EXECUTING)
    Offer.objects.filter(pk=offer.pk).update(status=OfferStatus.ADJUDICATED)
    with patch("apps.emergencies.views.read_case_variable", return_value="409"):
        response = client_as(auditor).get(reverse("emergencies:monitor"))
    html = response.content.decode()
    assert response.context["rows"][0]["no_stock"]
    assert "falta de stock" in html
    assert "Bonita" not in html and "409" not in html
