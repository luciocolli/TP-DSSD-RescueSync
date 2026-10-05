"""ONG list and detail views."""

import pytest
from django.urls import reverse

from apps.organizations.models import Certification, InventoryItem

pytestmark = pytest.mark.django_db

ALL_ROLE_FIXTURES = ["operador", "coordinador", "rep_ong", "auditor"]


@pytest.mark.parametrize("role_fixture", ALL_ROLE_FIXTURES)
def test_list_open_to_all_roles(request, client_as, role_fixture, ong):
    user = request.getfixturevalue(role_fixture)
    response = client_as(user).get(reverse("organizations:list"))
    assert response.status_code == 200
    assert ong in response.context["ongs"]


def test_list_shows_active_ongs_only(client_as, auditor, ong, other_ong):
    other_ong.is_active = False
    other_ong.save()
    response = client_as(auditor).get(reverse("organizations:list"))
    assert list(response.context["ongs"]) == [ong]


@pytest.mark.parametrize("role_fixture", ALL_ROLE_FIXTURES)
def test_detail_open_to_all_roles(request, client_as, role_fixture, ong):
    user = request.getfixturevalue(role_fixture)
    response = client_as(user).get(reverse("organizations:detail", args=[ong.pk]))
    assert response.status_code == 200
    assert response.context["ong"] == ong


def test_detail_exposes_certifications_and_inventory(client_as, auditor, ong, other_ong):
    cert = Certification.objects.create(ong=ong, certification_type="Rescate")
    Certification.objects.create(ong=other_ong, certification_type="Ajena")
    item = InventoryItem.objects.create(ong=ong, resource_type="agua", available_quantity=5)
    response = client_as(auditor).get(reverse("organizations:detail", args=[ong.pk]))
    assert list(response.context["certifications"]) == [cert]
    assert list(response.context["inventory"]) == [item]


def test_detail_unknown_ong_is_404(client_as, auditor):
    assert client_as(auditor).get(reverse("organizations:detail", args=[9999])).status_code == 404


def test_detail_of_inactive_ong_is_still_reachable(client_as, auditor, ong):
    ong.is_active = False
    ong.save()
    assert client_as(auditor).get(reverse("organizations:detail", args=[ong.pk])).status_code == 200


@pytest.mark.parametrize("name", ["organizations:list", "organizations:detail"])
def test_anonymous_is_redirected_to_login(client, ong, name):
    args = [ong.pk] if name.endswith("detail") else []
    response = client.get(reverse(name, args=args))
    assert response.status_code == 302
    assert response.url.startswith(reverse("accounts:login"))
