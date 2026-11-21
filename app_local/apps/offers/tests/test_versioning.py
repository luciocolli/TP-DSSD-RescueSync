"""Offer traceability: every create/edit writes an OfferVersion snapshot."""

import pytest
from django.urls import reverse

from apps.emergencies.models import EmergencyStatus
from apps.offers.models import Offer, OfferStatus, OfferVersion

pytestmark = pytest.mark.django_db


def _data(lot, **extra):
    return {
        "emergency": lot.emergency_id,
        "lot": lot.pk,
        "quantity_committed": 10,
        "notes": "",
        **extra,
    }


def test_create_writes_version_one_with_snapshot(client_as, rep_ong, lot):
    response = client_as(rep_ong).post(reverse("offers:create"), _data(lot))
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
        "partners": [],
    }


def test_edit_bumps_version_and_snapshots(client_as, rep_ong, offer, lot):
    OfferVersion.objects.create(
        offer=offer, version_number=1, snapshot=offer.snapshot(), changed_by=rep_ong
    )
    response = client_as(rep_ong).post(
        reverse("offers:edit", args=[offer.pk]),
        _data(lot, quantity_committed=25),
    )
    offer.refresh_from_db()
    assert response.status_code == 302
    assert offer.version == 2
    assert offer.quantity_committed == 25
    latest = offer.versions.first()
    assert latest.version_number == 2
    assert latest.snapshot["quantity_committed"] == 25
    assert set(latest.snapshot) == {"quantity_committed", "notes", "status", "version", "partners"}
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


def test_version_history_shows_the_status_label(offer, make_user):
    version = OfferVersion(offer=offer, version_number=9, snapshot={"status": "submitted"})
    assert version.status_display == OfferStatus.SUBMITTED.label
    assert OfferVersion(offer=offer, version_number=9, snapshot={}).status_display == ""
