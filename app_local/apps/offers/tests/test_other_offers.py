"""Read-only panel with the other ONGs' offers on the emergency, and Emergency.partner_ongs."""

import pytest
from django.urls import reverse

from apps.accounts.rbac import ROLE_ONG
from apps.emergencies.models import EmergencyStatus, Lot
from apps.offers.forms import OfferForm
from apps.offers.models import Offer, OfferStatus
from apps.organizations.models import ONG

pytestmark = pytest.mark.django_db

URL = "/offers/other/"
HTMX = {"HX-Request": "true"}


@pytest.fixture
def third_ong(db):
    return ONG.objects.create(name="ONG Tercera")


@pytest.fixture
def other_rep(make_user, other_ong):
    return make_user(ROLE_ONG, ong=other_ong)


def _offer(lot, ong, user, status=OfferStatus.SUBMITTED, qty=5):
    return Offer.objects.create(
        lot=lot, ong=ong, quantity_committed=qty, status=status, submitted_by=user
    )


def test_form_has_no_partner_field_and_emergency_triggers_htmx(rep_ong):
    form = OfferForm(user=rep_ong)
    assert "partner_ongs" not in form.fields
    attrs = form.fields["emergency"].widget.attrs
    assert attrs["hx-get"] == "/offers/lots/"
    assert attrs["hx-target"] == "#id_lot"
    assert attrs["hx-trigger"] == "change"
    assert "hx-get" not in form.fields["lot"].widget.attrs


def test_partial_lists_other_ongs_visible_offers_on_same_emergency(
    client_as, rep_ong, other_rep, ong, other_ong, third_ong, lot, make_emergency
):
    sibling_lot = Lot.objects.create(
        emergency=lot.emergency, resource_type="mantas", quantity_required=20
    )
    own = _offer(lot, ong, rep_ong)
    submitted = _offer(lot, other_ong, other_rep)
    validated = _offer(sibling_lot, third_ong, other_rep, status=OfferStatus.VALIDATED)
    hidden = [
        _offer(lot, other_ong, other_rep, status=status)
        for status in (OfferStatus.DRAFT, OfferStatus.WITHDRAWN, OfferStatus.REJECTED)
    ]
    foreign_lot = Lot.objects.create(
        emergency=make_emergency(EmergencyStatus.LOTS_PUBLISHED),
        resource_type="agua",
        quantity_required=10,
    )
    foreign = _offer(foreign_lot, other_ong, other_rep)

    response = client_as(rep_ong).get(URL, {"emergency": lot.emergency_id}, headers=HTMX)

    assert response.status_code == 200
    assert [t.name for t in response.templates][0] == "offers/_other_offers.html"
    listed = set(response.context["other_offers"])
    assert listed == {submitted, validated}
    assert own not in listed
    assert foreign not in listed
    assert not listed & set(hidden)
    assert b"ONG Otra" in response.content
    assert b"ONG Tercera" in response.content


@pytest.mark.parametrize("emergency_param", [None, "", "abc", "999999"])
def test_partial_without_valid_emergency_shows_prompt(client_as, rep_ong, emergency_param):
    params = {} if emergency_param is None else {"emergency": emergency_param}
    response = client_as(rep_ong).get(URL, params, headers=HTMX)
    assert response.status_code == 200
    assert response.context["other_offers"] is None
    assert "Elegi una emergencia" in response.content.decode()


def test_partial_empty_state_when_no_other_ong_offered(client_as, rep_ong, offer):
    response = client_as(rep_ong).get(URL, {"emergency": offer.lot.emergency_id}, headers=HTMX)
    assert list(response.context["other_offers"]) == []
    assert "Todavia ninguna otra ONG oferto" in response.content.decode()


@pytest.mark.parametrize("role_fixture", ["operador", "coordinador", "auditor"])
def test_partial_forbidden_for_non_representatives(request, client_as, role_fixture, lot):
    user = request.getfixturevalue(role_fixture)
    response = client_as(user).get(URL, {"emergency": lot.emergency_id}, headers=HTMX)
    assert response.status_code == 403


def test_partial_without_htmx_header_is_404_for_representative(client_as, rep_ong, lot):
    assert client_as(rep_ong).get(URL, {"emergency": lot.emergency_id}).status_code == 404


def test_partial_without_htmx_header_is_404_for_anonymous(client, lot):
    assert client.get(URL, {"emergency": lot.emergency_id}).status_code == 404


def test_create_page_renders_panel_container(client_as, rep_ong):
    response = client_as(rep_ong).get(reverse("offers:create"))
    content = response.content.decode()
    assert response.status_code == 200
    assert 'id="other-offers"' in content
    assert 'hx-trigger="change from:#id_emergency"' in content
    assert "Elegi una emergencia" in content


def test_create_with_errors_keeps_panel_for_selected_lot(
    client_as, rep_ong, other_rep, other_ong, lot
):
    other = _offer(lot, other_ong, other_rep)
    data = {"emergency": lot.emergency_id, "lot": lot.pk, "quantity_committed": -1, "notes": ""}
    response = client_as(rep_ong).post(reverse("offers:create"), data)
    assert response.status_code == 200
    assert list(response.context["other_offers"]) == [other]


def test_edit_page_prerenders_panel_for_offer_lot(client_as, rep_ong, other_rep, other_ong, offer):
    other = _offer(offer.lot, other_ong, other_rep)
    response = client_as(rep_ong).get(reverse("offers:edit", args=[offer.pk]))
    assert response.status_code == 200
    assert list(response.context["other_offers"]) == [other]
    assert "ONG Otra" in response.content.decode()


def test_detail_lists_other_ongs_in_emergency(client_as, rep_ong, other_rep, other_ong, offer):
    _offer(offer.lot, other_ong, other_rep)
    response = client_as(rep_ong).get(reverse("offers:detail", args=[offer.pk]))
    assert list(response.context["other_ongs"]) == [other_ong]
    assert "Otras ONGs en la emergencia" in response.content.decode()


def test_emergency_partner_ongs_are_distinct_visible_ongs(
    rep_ong, other_rep, ong, other_ong, third_ong, lot
):
    sibling_lot = Lot.objects.create(
        emergency=lot.emergency, resource_type="mantas", quantity_required=20
    )
    _offer(lot, ong, rep_ong)
    _offer(sibling_lot, ong, rep_ong, status=OfferStatus.ADJUDICATED)
    _offer(lot, other_ong, other_rep, status=OfferStatus.VALIDATED)
    _offer(lot, third_ong, other_rep, status=OfferStatus.DRAFT)
    assert list(lot.emergency.partner_ongs) == [ong, other_ong]


def test_emergency_visible_offers_exclude_private_statuses(rep_ong, ong, lot):
    visible = _offer(lot, ong, rep_ong)
    _offer(lot, ong, rep_ong, status=OfferStatus.WITHDRAWN)
    assert list(lot.emergency.visible_offers()) == [visible]


def test_other_offers_route_path():
    assert reverse("offers:other_offers") == URL
