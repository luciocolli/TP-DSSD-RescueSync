"""CU03: the ONGs are notified when an emergency opens its offer window."""

import json
from unittest.mock import patch

import pytest
from django.urls import reverse

from apps.emergencies.models import EmergencyStatus
from apps.offers.models import Notification
from apps.offers.notifications import MAX_LENGTH, notify_new_call

pytestmark = pytest.mark.django_db

ADVANCE = "apps.emergencies.views.advance_lot_publication"
LOTS = {"lotes_data": json.dumps([{"resource_type": "agua", "quantity_required": 100}])}


def test_publishing_lots_notifies_every_active_ong_once(
    client_as, coordinador, emergency, ong, other_ong
):
    other_ong.is_active = False
    other_ong.save()
    url = reverse("emergencies:lot_create", args=[emergency.pk])
    with patch(ADVANCE):
        client_as(coordinador).post(url, LOTS)
        client_as(coordinador).post(url, LOTS)  # more lots on a published call: no new notice

    notice = Notification.objects.get()
    assert (notice.ong, notice.emergency, notice.selected) == (ong, emergency, None)
    assert notice.message.startswith("Nueva convocatoria: ")
    assert "Agua potable (litros) x100" in notice.message
    assert f"Cierra en {emergency.convocatoria_window_minutes} minutos." in notice.message


def test_long_call_message_is_cut_to_the_field(emergency, ong):
    for _ in range(30):
        emergency.lots.create(resource_type="agua", quantity_required=123456)
    notify_new_call(emergency)
    message = Notification.objects.get().message
    assert len(message) == MAX_LENGTH and message.endswith("...")


def test_call_notice_links_to_the_offer_form_without_adjudication_badge(
    client_as, rep_ong, emergency
):
    emergency.status = EmergencyStatus.LOTS_PUBLISHED
    emergency.save()
    emergency.lots.create(resource_type="agua", quantity_required=10)
    notify_new_call(emergency)

    html = client_as(rep_ong).get(reverse("offers:notifications")).content.decode()
    assert "Nueva convocatoria" in html
    assert reverse("offers:create") in html
    assert "No seleccionada" not in html
