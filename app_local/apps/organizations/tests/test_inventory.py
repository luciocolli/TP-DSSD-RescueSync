"""Inventory management of the ONG representative."""

import pytest
from django.urls import reverse

from apps.emergencies.models import EmergencyStatus
from apps.offers.models import OfferStatus
from apps.organizations.models import InventoryItem
from apps.organizations.stock import committed_units

pytestmark = pytest.mark.django_db


def test_list_shows_only_own_ong(client_as, rep_ong, ong, other_ong):
    InventoryItem.objects.create(ong=ong, resource_type="agua", available_quantity=5)
    InventoryItem.objects.create(ong=other_ong, resource_type="agua", available_quantity=9)
    response = client_as(rep_ong).get(reverse("organizations:inventory"))
    assert [i.available_quantity for i in response.context["items"]] == [5]


def test_create_assigns_user_ong(client_as, rep_ong, ong):
    client_as(rep_ong).post(
        reverse("organizations:inventory_create"),
        {"resource_type": "mantas", "available_quantity": 40},
    )
    assert InventoryItem.objects.get().ong == ong


def test_duplicate_resource_type_is_rejected(client_as, rep_ong, ong):
    InventoryItem.objects.create(ong=ong, resource_type="mantas", available_quantity=1)
    response = client_as(rep_ong).post(
        reverse("organizations:inventory_create"),
        {"resource_type": "mantas", "available_quantity": 40},
    )
    assert response.status_code == 200
    assert "resource_type" in response.context["form"].errors


def test_edit_and_delete_own_item(client_as, rep_ong, ong):
    item = InventoryItem.objects.create(ong=ong, resource_type="agua", available_quantity=1)
    client = client_as(rep_ong)
    client.post(
        reverse("organizations:inventory_edit", args=[item.pk]),
        {"resource_type": "agua", "available_quantity": 70},
    )
    item.refresh_from_db()
    assert item.available_quantity == 70
    client.post(reverse("organizations:inventory_delete", args=[item.pk]))
    assert not InventoryItem.objects.exists()


def test_other_ong_items_are_not_reachable(client_as, rep_ong, other_ong):
    item = InventoryItem.objects.create(ong=other_ong, resource_type="agua", available_quantity=1)
    client = client_as(rep_ong)
    assert client.get(reverse("organizations:inventory_edit", args=[item.pk])).status_code == 404
    assert client.post(reverse("organizations:inventory_delete", args=[item.pk])).status_code == 404
    assert InventoryItem.objects.exists()


def test_inventory_only_for_ong_representative(client_as, coordinador):
    assert client_as(coordinador).get(reverse("organizations:inventory")).status_code == 403


def _adjudicate(offer, status=EmergencyStatus.ADJUDICATED, split=None):
    emergency = offer.lot.emergency
    emergency.status = status
    emergency.national_commitments = split or []
    emergency.save()
    offer.status = OfferStatus.ADJUDICATED
    offer.save()


def test_adjudicated_offer_counts_for_its_owner_until_bonita_reports(offer, ong):
    _adjudicate(offer)
    assert committed_units(ong) == {"agua": 10}


def test_national_split_counts_each_consortium_member(offer, ong, other_ong):
    ong.tax_id, other_ong.tax_id = "A", "B"
    ong.save()
    other_ong.save()
    split = [
        {"offer_id": offer.pk, "ong_tax_id": "A", "resource_type": "agua", "quantity": 6},
        {"offer_id": offer.pk, "ong_tax_id": "B", "resource_type": "agua", "quantity": 4},
    ]
    _adjudicate(offer, split=split)
    assert committed_units(ong) == {"agua": 6}
    assert committed_units(other_ong) == {"agua": 4}


def test_closed_emergency_releases_the_units(offer, ong):
    _adjudicate(offer, status=EmergencyStatus.CLOSED)
    assert committed_units(ong) == {}


def test_list_shows_declared_committed_and_free(client_as, rep_ong, ong, offer):
    InventoryItem.objects.create(ong=ong, resource_type="agua", available_quantity=25)
    _adjudicate(offer)
    item = client_as(rep_ong).get(reverse("organizations:inventory")).context["items"][0]
    assert (item.available_quantity, item.committed, item.free) == (25, 10, 15)
