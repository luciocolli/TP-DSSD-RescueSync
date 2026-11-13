"""ONG side of the process: withdraw, mark activities finished, notifications."""

from unittest.mock import patch

import pytest
from django.urls import reverse

from apps.accounts.context_processors import role_flags
from apps.bonita.services import TASK_FINISH
from apps.emergencies.models import EmergencyStatus
from apps.offers.models import Notification, Offer, OfferStatus

pytestmark = pytest.mark.django_db


@pytest.fixture
def complete_task():
    with patch("apps.offers.views.complete_task", return_value=True) as mock:
        yield mock


@pytest.fixture
def executing(offer, other_ong, make_user):
    emergency = offer.lot.emergency
    emergency.status = EmergencyStatus.EXECUTING
    emergency.save()
    offer.status = OfferStatus.ADJUDICATED
    offer.save()
    other_rep = make_user("representante_ong", ong=other_ong)
    Offer.objects.create(
        lot=offer.lot,
        ong=other_ong,
        quantity_committed=5,
        status=OfferStatus.ADJUDICATED,
        submitted_by=other_rep,
    )
    return emergency, other_rep


def test_finish_waits_for_every_ong(client_as, rep_ong, executing, complete_task):
    emergency, other_rep = executing
    url = reverse("offers:finish", args=[emergency.pk])

    client_as(rep_ong).post(url)
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.EXECUTING
    complete_task.assert_not_called()

    client_as(other_rep).post(url)
    emergency.refresh_from_db()
    assert emergency.status == EmergencyStatus.CLOSED
    assert complete_task.call_args.args == (emergency, TASK_FINISH)
    assert not Offer.objects.filter(lot__emergency=emergency, finished_at__isnull=True).exists()


def test_finish_unknown_to_ong_without_adjudicated_offers(
    client_as, executing, make_user, complete_task
):
    from apps.organizations.models import ONG

    stranger = make_user("representante_ong", ong=ONG.objects.create(name="Tercera"))
    emergency, _ = executing
    assert (
        client_as(stranger).post(reverse("offers:finish", args=[emergency.pk])).status_code == 404
    )


def test_finish_requires_executing(client_as, rep_ong, offer, complete_task):
    url = reverse("offers:finish", args=[offer.lot.emergency_id])
    assert client_as(rep_ong).post(url).status_code == 404


def test_detail_offers_finish_button_only_while_executing(client_as, rep_ong, executing, offer):
    response = client_as(rep_ong).get(reverse("offers:detail", args=[offer.pk]))
    assert response.context["can_finish"] is True


def test_withdraw_inside_window_keeps_a_version(client_as, rep_ong, offer):
    client_as(rep_ong).post(reverse("offers:withdraw", args=[offer.pk]))
    offer.refresh_from_db()
    assert offer.status == OfferStatus.WITHDRAWN
    assert offer.version == 2
    assert offer.versions.get(version_number=2).snapshot["status"] == "withdrawn"


def test_withdraw_after_window_is_refused(client_as, rep_ong, offer):
    emergency = offer.lot.emergency
    emergency.status = EmergencyStatus.AWAITING_VALIDATION
    emergency.save()
    client_as(rep_ong).post(reverse("offers:withdraw", args=[offer.pk]))
    offer.refresh_from_db()
    assert offer.status == OfferStatus.SUBMITTED


def test_withdraw_requires_post(client_as, rep_ong, offer):
    assert client_as(rep_ong).get(reverse("offers:withdraw", args=[offer.pk])).status_code == 405


def test_notifications_are_listed_and_marked_read(client_as, rep_ong, ong, emergency):
    Notification.objects.create(ong=ong, emergency=emergency, message="Elegida", selected=True)
    request = type("R", (), {"user": rep_ong})()
    assert role_flags(request)["unread_notifications"] == 1

    response = client_as(rep_ong).get(reverse("offers:notifications"))

    assert [n.message for n in response.context["notifications"]] == ["Elegida"]
    assert role_flags(request)["unread_notifications"] == 0
