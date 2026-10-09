"""HTMX partial with the lot options of the emergency picked on the offer form."""

import pytest
from django.urls import reverse

from apps.emergencies.models import EmergencyStatus, Lot

pytestmark = pytest.mark.django_db

URL = "/offers/lots/"
HTMX = {"HX-Request": "true"}


def test_lists_only_lots_of_requested_emergency(client_as, rep_ong, lot, make_emergency):
    sibling = Lot.objects.create(
        emergency=lot.emergency, resource_type="mantas", quantity_required=20
    )
    foreign = Lot.objects.create(
        emergency=make_emergency(EmergencyStatus.LOTS_PUBLISHED),
        resource_type="medicos",
        quantity_required=3,
    )

    response = client_as(rep_ong).get(URL, {"emergency": lot.emergency_id}, headers=HTMX)

    assert response.status_code == 200
    assert [t.name for t in response.templates][0] == "offers/_lot_options.html"
    assert set(response.context["lots"]) == {lot, sibling}
    assert foreign not in set(response.context["lots"])
    content = response.content.decode()
    assert "Selecciona un lote" in content
    assert f'<option value="{lot.pk}">Agua potable (litros) x100</option>' in content
    assert f'<option value="{sibling.pk}">Mantas / abrigo x20</option>' in content


def test_excludes_lots_of_emergency_not_taking_offers(client_as, rep_ong, make_emergency):
    closed = make_emergency(EmergencyStatus.AWAITING_VALIDATION)
    Lot.objects.create(emergency=closed, resource_type="agua", quantity_required=5)

    response = client_as(rep_ong).get(URL, {"emergency": closed.pk}, headers=HTMX)

    assert response.status_code == 200
    assert list(response.context["lots"]) == []


@pytest.mark.parametrize("emergency_param", [None, "", "abc", "999999"])
def test_without_valid_emergency_renders_only_placeholder(client_as, rep_ong, lot, emergency_param):
    params = {} if emergency_param is None else {"emergency": emergency_param}
    response = client_as(rep_ong).get(URL, params, headers=HTMX)
    content = response.content.decode()
    assert response.status_code == 200
    assert list(response.context["lots"]) == []
    assert content.count("<option") == 1
    assert '<option value="">Selecciona un lote</option>' in content


@pytest.mark.parametrize("role_fixture", ["operador", "coordinador", "auditor"])
def test_forbidden_for_non_representatives(request, client_as, role_fixture, lot):
    user = request.getfixturevalue(role_fixture)
    response = client_as(user).get(URL, {"emergency": lot.emergency_id}, headers=HTMX)
    assert response.status_code == 403


def test_without_htmx_header_is_404_for_representative(client_as, rep_ong, lot):
    assert client_as(rep_ong).get(URL, {"emergency": lot.emergency_id}).status_code == 404


def test_without_htmx_header_is_404_for_anonymous(client, lot):
    assert client.get(URL, {"emergency": lot.emergency_id}).status_code == 404


def test_lot_options_route_path():
    assert reverse("offers:lot_options") == URL
