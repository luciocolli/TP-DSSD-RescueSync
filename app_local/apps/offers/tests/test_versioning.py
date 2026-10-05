"""Offer traceability: every create/edit writes an OfferVersion snapshot."""

import pytest
from django.urls import reverse

from apps.emergencies.models import EmergencyStatus
from apps.offers.models import Offer, OfferStatus, OfferVersion
from apps.organizations.models import ONG

pytestmark = pytest.mark.django_db


@pytest.fixture
def partners(db):
    return [ONG.objects.create(name=n) for n in ("Beta", "Gamma")]


def _data(lot, **extra):
    return {"lot": lot.pk, "quantity_committed": 10, "notes": "", **extra}


def test_create_writes_version_one_with_snapshot(client_as, rep_ong, lot, partners):
    response = client_as(rep_ong).post(
        reverse("offers:create"), _data(lot, partner_ongs=[p.pk for p in partners])
    )
    offer = Offer.objects.get()
    version = OfferVersion.objects.get(offer=offer)
    assert response.status_code == 302
    assert offer.status == OfferStatus.SUBMITTED
    assert version.version_number == 1
    assert version.changed_by == rep_ong
    assert version.snapshot == {
        "quantity_committed": 10,
        "notes": "",
        "status": "submitted",
        "version": 1,
        "partner_ong_ids": sorted(p.pk for p in partners),
    }


def test_edit_bumps_version_and_snapshots_partners(client_as, rep_ong, offer, lot, partners):
    OfferVersion.objects.create(
        offer=offer, version_number=1, snapshot=offer.snapshot(), changed_by=rep_ong
    )
    response = client_as(rep_ong).post(
        reverse("offers:edit", args=[offer.pk]),
        _data(lot, quantity_committed=25, partner_ongs=[partners[0].pk]),
    )
    offer.refresh_from_db()
    assert response.status_code == 302
    assert offer.version == 2
    assert offer.quantity_committed == 25
    latest = offer.versions.first()
    assert latest.version_number == 2
    assert latest.snapshot["quantity_committed"] == 25
    assert latest.snapshot["partner_ong_ids"] == [partners[0].pk]
    assert offer.versions.count() == 2


def test_repeated_edits_keep_incrementing(client_as, rep_ong, offer, lot):
    client = client_as(rep_ong)
    url = reverse("offers:edit", args=[offer.pk])
    for qty in (11, 12, 13):
        client.post(url, _data(lot, quantity_committed=qty))
    offer.refresh_from_db()
    assert offer.version == 4
    assert sorted(offer.versions.values_list("version_number", flat=True)) == [2, 3, 4]


def test_invalid_edit_does_not_bump_version(client_as, rep_ong, offer, lot):
    response = client_as(rep_ong).post(
        reverse("offers:edit", args=[offer.pk]), _data(lot, quantity_committed=-1)
    )
    offer.refresh_from_db()
    assert response.status_code == 200
    assert offer.version == 1
    assert not offer.versions.exists()


@pytest.mark.parametrize(
    "emergency_status",
    [
        EmergencyStatus.AWAITING_VALIDATION,
        EmergencyStatus.AWAITING_DECISION,
        EmergencyStatus.ADJUDICATED,
        EmergencyStatus.CLOSED,
    ],
)
def test_no_edit_when_window_is_closed(client_as, rep_ong, offer, lot, emergency_status):
    lot.emergency.status = emergency_status
    lot.emergency.save()
    response = client_as(rep_ong).post(
        reverse("offers:edit", args=[offer.pk]), _data(lot, quantity_committed=99)
    )
    offer.refresh_from_db()
    assert response.status_code == 302
    assert response.url == offer.get_absolute_url()
    assert offer.quantity_committed == 10
    assert offer.version == 1
    assert not offer.versions.exists()


@pytest.mark.parametrize(
    "offer_status",
    [OfferStatus.VALIDATED, OfferStatus.REJECTED, OfferStatus.ADJUDICATED, OfferStatus.WITHDRAWN],
)
def test_no_edit_when_status_is_final(client_as, rep_ong, offer, lot, offer_status):
    offer.status = offer_status
    offer.save()
    response = client_as(rep_ong).post(
        reverse("offers:edit", args=[offer.pk]), _data(lot, quantity_committed=99)
    )
    offer.refresh_from_db()
    assert response.status_code == 302
    assert offer.quantity_committed == 10
    assert offer.version == 1


@pytest.mark.parametrize("offer_status", [OfferStatus.DRAFT, OfferStatus.SUBMITTED])
def test_edit_allowed_for_draft_and_submitted(client_as, rep_ong, offer, lot, offer_status):
    offer.status = offer_status
    offer.save()
    client_as(rep_ong).post(
        reverse("offers:edit", args=[offer.pk]), _data(lot, quantity_committed=42)
    )
    offer.refresh_from_db()
    assert offer.quantity_committed == 42


def test_detail_reports_editable_flag(client_as, rep_ong, offer):
    client = client_as(rep_ong)
    url = reverse("offers:detail", args=[offer.pk])
    assert client.get(url).context["editable"] is True
    offer.lot.emergency.status = EmergencyStatus.AWAITING_VALIDATION
    offer.lot.emergency.save()
    assert client.get(url).context["editable"] is False


def test_detail_lists_versions(client_as, rep_ong, offer):
    OfferVersion.objects.create(
        offer=offer, version_number=1, snapshot=offer.snapshot(), changed_by=rep_ong
    )
    response = client_as(rep_ong).get(reverse("offers:detail", args=[offer.pk]))
    assert [v.version_number for v in response.context["versions"]] == [1]
