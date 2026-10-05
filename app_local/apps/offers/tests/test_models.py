"""Offer and OfferVersion models."""

import pytest
from django.db import IntegrityError, transaction

from apps.offers.models import Offer, OfferStatus, OfferVersion
from apps.organizations.models import ONG

pytestmark = pytest.mark.django_db


def test_offer_defaults(offer):
    assert offer.version == 1
    fresh = Offer.objects.create(
        lot=offer.lot, ong=offer.ong, quantity_committed=1, submitted_by=offer.submitted_by
    )
    assert fresh.status == OfferStatus.DRAFT
    assert fresh.version == 1


def test_offer_str_mentions_pk_ong_and_lot(offer):
    assert str(offer) == f"Oferta #{offer.pk} {offer.ong} -> {offer.lot}"


def test_offer_get_absolute_url(offer):
    assert offer.get_absolute_url() == f"/offers/{offer.pk}/"


def test_snapshot_without_pk_has_no_partners(lot, ong, rep_ong):
    unsaved = Offer(
        lot=lot, ong=ong, quantity_committed=7, notes="n", submitted_by=rep_ong, status="draft"
    )
    assert unsaved.snapshot() == {
        "quantity_committed": 7,
        "notes": "n",
        "status": "draft",
        "version": 1,
        "partner_ong_ids": [],
    }


def test_snapshot_with_pk_and_sorted_partner_ids(offer):
    partners = [ONG.objects.create(name=f"P{i}") for i in range(3)]
    offer.partner_ongs.add(partners[2], partners[0], partners[1])
    snap = offer.snapshot()
    assert snap["partner_ong_ids"] == sorted(p.pk for p in partners)
    assert snap["quantity_committed"] == 10
    assert snap["status"] == "submitted"


def test_snapshot_is_json_serializable(offer):
    import json

    json.dumps(offer.snapshot())


def test_version_str(offer, rep_ong):
    version = OfferVersion.objects.create(
        offer=offer, version_number=3, snapshot={}, changed_by=rep_ong
    )
    assert str(version) == f"Offer #{offer.pk} v3"


def test_version_number_is_unique_per_offer(offer, rep_ong):
    OfferVersion.objects.create(offer=offer, version_number=1, snapshot={}, changed_by=rep_ong)
    with pytest.raises(IntegrityError), transaction.atomic():
        OfferVersion.objects.create(offer=offer, version_number=1, snapshot={}, changed_by=rep_ong)


def test_version_number_can_repeat_across_offers(offer, lot, other_ong, rep_ong):
    other = Offer.objects.create(lot=lot, ong=other_ong, quantity_committed=1, submitted_by=rep_ong)
    OfferVersion.objects.create(offer=offer, version_number=1, snapshot={}, changed_by=rep_ong)
    OfferVersion.objects.create(offer=other, version_number=1, snapshot={}, changed_by=rep_ong)
    assert OfferVersion.objects.count() == 2


def test_versions_are_ordered_newest_first(offer, rep_ong):
    for number in (1, 3, 2):
        OfferVersion.objects.create(
            offer=offer, version_number=number, snapshot={}, changed_by=rep_ong
        )
    assert [v.version_number for v in offer.versions.all()] == [3, 2, 1]


def test_deleting_offer_cascades_to_versions(offer, rep_ong):
    OfferVersion.objects.create(offer=offer, version_number=1, snapshot={}, changed_by=rep_ong)
    offer.delete()
    assert not OfferVersion.objects.exists()
