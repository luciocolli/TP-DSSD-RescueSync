"""Tests for the dashboard view: status labels rendered in Spanish."""

import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.rbac import ROLE_OPERADOR
from apps.dashboard.views import _bucket_by_status
from apps.emergencies.models import Emergency, EmergencyStatus, Lot
from apps.offers.models import Offer, OfferStatus
from apps.organizations.models import ONG


@pytest.fixture
def fixture_data(muni, operador, ong, locality):
    e1 = Emergency.objects.create(
        municipality=muni,
        operator=operador,
        disaster_type="inundacion",
        severity="high",
        locality=locality,
        status=EmergencyStatus.REGISTERED,
    )
    Emergency.objects.create(
        municipality=muni,
        operator=operador,
        disaster_type="incendio",
        severity="medium",
        locality=locality,
        status=EmergencyStatus.LOTS_PUBLISHED,
    )
    lot = Lot.objects.create(emergency=e1, resource_type="agua", quantity_required=100)
    Offer.objects.create(
        lot=lot,
        ong=ong,
        quantity_committed=50,
        status=OfferStatus.SUBMITTED,
        submitted_by=operador,
    )


@pytest.mark.django_db
def test_dashboard_renders_spanish_status_labels(client, auditor, fixture_data):
    client.force_login(auditor)
    response = client.get(reverse("dashboard:home"))
    assert response.status_code == 200
    body = response.content.decode()
    assert "Registrada" in body
    assert "Lotes publicados" in body
    assert "Cargada" in body
    for slug in ("registered", "lots_published", "submitted"):
        assert slug not in body


@pytest.mark.django_db
def test_dashboard_blocks_non_auditor_role(client, muni, fixture_data):
    op_user = User.objects.create_user(
        username="op2", password="x", role=ROLE_OPERADOR, municipality=muni
    )
    client.force_login(op_user)
    response = client.get(reverse("dashboard:home"))
    assert response.status_code == 403


# ---- aggregations ----


@pytest.mark.django_db
def test_bucket_by_status_counts_with_labels(make_emergency):
    make_emergency(EmergencyStatus.REGISTERED)
    make_emergency(EmergencyStatus.REGISTERED)
    make_emergency(EmergencyStatus.ADJUDICATED)
    buckets = _bucket_by_status(Emergency.objects, EmergencyStatus)
    assert {b["status"]: b["count"] for b in buckets} == {"Registrada": 2, "Adjudicada": 1}


@pytest.mark.django_db
def test_bucket_by_status_is_empty_without_rows():
    assert _bucket_by_status(Emergency.objects, EmergencyStatus) == []


@pytest.mark.django_db
def test_bucket_by_status_is_ordered_by_status_value(make_emergency):
    make_emergency(EmergencyStatus.REGISTERED)
    make_emergency(EmergencyStatus.ADJUDICATED)
    make_emergency(EmergencyStatus.LOTS_PUBLISHED)
    labels = [b["status"] for b in _bucket_by_status(Emergency.objects, EmergencyStatus)]
    assert labels == ["Adjudicada", "Lotes publicados", "Registrada"]


@pytest.mark.django_db
def test_partner_percentage_is_zero_without_offers(client_as, auditor):
    context = client_as(auditor).get(reverse("dashboard:home")).context
    assert context["total_offers"] == 0
    assert context["offers_with_partners"] == 0
    assert context["offers_with_partners_pct"] == 0


@pytest.mark.django_db
def test_partner_percentage_counts_each_offer_once(
    client_as, auditor, lot, ong, other_ong, operador
):
    third = ONG.objects.create(name="Tercera")
    offers = [
        Offer.objects.create(lot=lot, ong=ong, quantity_committed=n, submitted_by=operador)
        for n in range(1, 5)
    ]
    # Two partners on one offer must still count as a single offer with partners.
    offers[0].partner_ongs.add(other_ong, third)
    context = client_as(auditor).get(reverse("dashboard:home")).context
    assert context["total_offers"] == 4
    assert context["offers_with_partners"] == 1
    assert context["offers_with_partners_pct"] == 25.0


@pytest.mark.django_db
def test_partner_percentage_is_rounded_to_one_decimal(
    client_as, auditor, lot, ong, other_ong, operador
):
    offers = [
        Offer.objects.create(lot=lot, ong=ong, quantity_committed=n, submitted_by=operador)
        for n in range(1, 4)
    ]
    offers[0].partner_ongs.add(other_ong)
    context = client_as(auditor).get(reverse("dashboard:home")).context
    assert context["offers_with_partners_pct"] == 33.3


@pytest.mark.django_db
def test_totals_only_count_active_ongs(client_as, auditor, ong, other_ong, lot):
    other_ong.is_active = False
    other_ong.save()
    context = client_as(auditor).get(reverse("dashboard:home")).context
    assert context["total_ongs"] == 1
    assert context["total_lots"] == 1
    assert context["total_emergencies"] == 1


@pytest.mark.django_db
@pytest.mark.parametrize("role_fixture", ["coordinador", "rep_ong", "auditor"])
def test_dashboard_open_to_allowed_roles(request, client_as, role_fixture):
    user = request.getfixturevalue(role_fixture)
    assert client_as(user).get(reverse("dashboard:home")).status_code == 200


@pytest.mark.django_db
def test_dashboard_redirects_anonymous(client):
    response = client.get(reverse("dashboard:home"))
    assert response.status_code == 302
    assert response.url.startswith(reverse("accounts:login"))
