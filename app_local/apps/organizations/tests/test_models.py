"""ONG, Certification and InventoryItem models."""

import pytest
from django.db import IntegrityError, transaction

from apps.organizations.models import ONG, Certification, InventoryItem

pytestmark = pytest.mark.django_db


def test_ong_str_is_name(ong):
    assert str(ong) == "ONG Demo"


def test_ong_name_is_unique(ong):
    with pytest.raises(IntegrityError), transaction.atomic():
        ONG.objects.create(name=ong.name)


def test_ong_is_active_by_default(ong):
    assert ong.is_active is True


def test_certification_str_and_default_level(ong):
    cert = Certification.objects.create(ong=ong, certification_type="Primeros auxilios")
    assert cert.level == "basic"
    assert str(cert) == "Primeros auxilios (Basico) - ONG Demo"


def test_inventory_item_str_and_default_quantity(ong):
    item = InventoryItem.objects.create(ong=ong, resource_type="agua")
    assert item.available_quantity == 0
    assert str(item) == "agua x0 (ONG Demo)"


def test_deleting_ong_cascades_to_certifications_and_inventory(ong):
    Certification.objects.create(ong=ong, certification_type="x")
    InventoryItem.objects.create(ong=ong, resource_type="agua")
    ong.delete()
    assert not Certification.objects.exists()
    assert not InventoryItem.objects.exists()
