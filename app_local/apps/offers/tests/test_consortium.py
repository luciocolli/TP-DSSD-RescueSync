"""Explicit consortium: the owner invites ONGs, which accept or reject while the window is open."""

from unittest.mock import patch

import pytest
from django.urls import reverse

from apps.bonita.services import consolidated_payload
from apps.dashboard import metrics
from apps.emergencies.models import EmergencyStatus
from apps.offers.models import Notification, Offer, OfferPartner, OfferStatus, PartnerStatus
from apps.offers.reasons import translate_reason

pytestmark = pytest.mark.django_db

TOKEN = "test-internal-token"


@pytest.fixture
def partner_rep(make_user, other_ong):
    other_ong.tax_id = "30-22222222-2"
    other_ong.save()
    return make_user("representante_ong", ong=other_ong)


def _data(lot, partners=(), **extra):
    return {
        "emergency": lot.emergency_id,
        "lot": lot.pk,
        "quantity_committed": 10,
        "notes": "",
        "partners": [o.pk for o in partners],
        **extra,
    }


def _set_status(emergency, status):
    emergency.status = status
    emergency.save()


# ---- invitations ----


def test_owner_cannot_invite_itself(client_as, rep_ong, lot, ong):
    client_as(rep_ong).post(reverse("offers:create"), _data(lot, partners=[ong]))
    assert not Offer.objects.exists()


def test_create_invites_partner_and_notifies(client_as, rep_ong, lot, other_ong):
    client_as(rep_ong).post(reverse("offers:create"), _data(lot, partners=[other_ong]))
    offer = Offer.objects.get()
    (invitation,) = offer.partners.all()
    assert (invitation.ong, invitation.status) == (other_ong, PartnerStatus.PENDING)
    notice = Notification.objects.get(ong=other_ong)
    assert (notice.offer, notice.selected) == (offer, None)
    assert notice.message.startswith(f"ONG Demo te invito a sumarte a su oferta #{offer.pk}")
    assert offer.versions.get().snapshot["partners"] == [{"ong": "ONG Otra", "status": "pending"}]


def test_edit_adds_and_removes_invitations(client_as, rep_ong, offer, other_ong, make_user):
    from apps.organizations.models import ONG

    third = ONG.objects.create(name="ONG Tercera")
    offer.partners.create(ong=other_ong, status=PartnerStatus.ACCEPTED)
    client_as(rep_ong).post(
        reverse("offers:edit", args=[offer.pk]), _data(offer.lot, partners=[third])
    )
    assert list(offer.partners.values_list("ong__name", "status")) == [("ONG Tercera", "pending")]
    assert Notification.objects.filter(ong=third).count() == 1
    offer.refresh_from_db()
    assert offer.version == 2  # an owner edit is a new version


@pytest.mark.parametrize(
    ("url_name", "status"),
    [("offers:accept_invitation", "accepted"), ("offers:reject_invitation", "rejected")],
)
def test_partner_answers_in_the_window(client_as, partner_rep, offer, url_name, status):
    offer.partners.create(ong=partner_rep.ong)
    response = client_as(partner_rep).post(reverse(url_name, args=[offer.pk]))
    invitation = offer.partners.get()
    assert response.status_code == 302
    assert invitation.status == status and invitation.responded_at is not None
    offer.refresh_from_db()
    assert offer.version == 1  # answering does not version the offer


def test_answer_refused_after_the_window(client_as, partner_rep, offer):
    offer.partners.create(ong=partner_rep.ong)
    _set_status(offer.lot.emergency, EmergencyStatus.AWAITING_VALIDATION)
    client_as(partner_rep).post(reverse("offers:accept_invitation", args=[offer.pk]))
    assert offer.partners.get().status == PartnerStatus.PENDING


def test_answer_requires_post_and_an_invitation(client_as, partner_rep, offer):
    url = reverse("offers:accept_invitation", args=[offer.pk])
    assert client_as(partner_rep).get(url).status_code == 405
    assert client_as(partner_rep).post(url).status_code == 404


def test_window_close_expires_pending_and_payload_sends_only_accepted(
    client, settings, offer, partner_rep
):
    from apps.organizations.models import ONG

    settings.BONITA_API_TOKEN = TOKEN
    offer.partners.create(ong=partner_rep.ong, status=PartnerStatus.ACCEPTED)
    late = ONG.objects.create(name="ONG Tarde", tax_id="30-33333333-3")
    offer.partners.create(ong=late)

    response = client.get(
        f"/api/emergencies/{offer.lot.emergency_id}/offers/", HTTP_X_INTERNAL_TOKEN=TOKEN
    )
    assert response.json()["offers"][0]["partner_tax_ids"] == ["30-22222222-2"]
    assert offer.partners.get(ong=late).status == PartnerStatus.EXPIRED
    assert offer.partners.get(ong=partner_rep.ong).status == PartnerStatus.ACCEPTED


def test_payload_without_partners_sends_an_empty_list(offer):
    assert consolidated_payload(offer.lot.emergency)["offers"][0]["partner_tax_ids"] == []


# ---- visibility ----


def test_invited_ong_sees_offer_read_only(client_as, partner_rep, offer):
    offer.partners.create(ong=partner_rep.ong)
    response = client_as(partner_rep).get(reverse("offers:detail", args=[offer.pk]))
    html = response.content.decode()
    assert response.status_code == 200
    assert reverse("offers:accept_invitation", args=[offer.pk]) in html
    assert reverse("offers:edit", args=[offer.pk]) not in html
    assert reverse("offers:withdraw", args=[offer.pk]) not in html


def test_not_invited_ong_cannot_open_the_offer(client_as, partner_rep, offer):
    assert client_as(partner_rep).get(reverse("offers:detail", args=[offer.pk])).status_code == 404


def test_partner_cannot_edit_withdraw_or_finish(client_as, partner_rep, offer):
    offer.partners.create(ong=partner_rep.ong, status=PartnerStatus.ACCEPTED)
    client = client_as(partner_rep)
    assert client.get(reverse("offers:edit", args=[offer.pk])).status_code == 404
    assert client.post(reverse("offers:withdraw", args=[offer.pk])).status_code == 404
    offer.status = OfferStatus.ADJUDICATED
    offer.save()
    _set_status(offer.lot.emergency, EmergencyStatus.EXECUTING)
    finish = reverse("offers:finish", args=[offer.lot.emergency_id])
    assert client.post(finish).status_code == 404


def test_offer_list_shows_invitations_with_actions(client_as, partner_rep, offer):
    offer.partners.create(ong=partner_rep.ong)
    response = client_as(partner_rep).get(reverse("offers:list"))
    html = response.content.decode()
    assert "Invitaciones a consorcios" in html
    assert reverse("offers:reject_invitation", args=[offer.pk]) in html


# ---- adjudication, metrics and reasons ----


def test_adjudication_notifies_accepted_partners(client_as, operador, offer, partner_rep):
    offer.partners.create(ong=partner_rep.ong, status=PartnerStatus.ACCEPTED)
    offer.status, offer.assignment, offer.quantity_enabled = "validated", "primary", 10
    offer.save()
    _set_status(offer.lot.emergency, EmergencyStatus.AWAITING_ADJUDICATION)
    with patch("apps.emergencies.views.complete_task", return_value=True) as complete:
        client_as(operador).post(
            reverse("emergencies:adjudicate", args=[offer.lot.emergency_id]),
            {"offers": [str(offer.pk)]},
        )
    notice = Notification.objects.get(ong=partner_rep.ong)
    assert notice.selected is True and notice.offer == offer
    assert (
        notice.message
        == f"La oferta #{offer.pk} de ONG Demo, en la que participas, fue seleccionada."
    )
    contract = complete.call_args.args[2]["ofertasAdjudicadasInput"]
    assert '"partner_tax_ids": ["30-22222222-2"]' in contract


def test_metric_consortium_counts_accepted_partners(offer, other_ong):
    offer.status = OfferStatus.ADJUDICATED
    offer.save()
    _set_status(offer.lot.emergency, EmergencyStatus.ADJUDICATED)
    OfferPartner.objects.create(offer=offer, ong=other_ong, status=PartnerStatus.REJECTED)
    assert metrics.consortium()["multi_ong_emergencies"] == 0
    OfferPartner.objects.filter(offer=offer).update(status=PartnerStatus.ACCEPTED)
    assert metrics.consortium()["multi_ong_emergencies"] == 1


@pytest.mark.parametrize(
    ("reason", "spanish"),
    [
        ("Caritas: ONG is not enabled.", "Caritas todavia no esta habilitada"),
        ("Caritas: no valid certification for agua.", "Caritas no tiene una certificacion vigente"),
    ],
)
def test_partner_reasons_are_translated(reason, spanish):
    assert translate_reason(reason).startswith(spanish)
