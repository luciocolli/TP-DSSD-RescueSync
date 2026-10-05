"""Tests for the dashboard view: status labels rendered in Spanish."""

import pytest
from django.urls import reverse

from apps.accounts.models import Municipality, User
from apps.accounts.rbac import ROLE_AUDITOR, ROLE_OPERADOR
from apps.emergencies.models import Emergency, EmergencyStatus, Lot
from apps.geo.models import Locality, Province
from apps.offers.models import Offer, OfferStatus
from apps.organizations.models import ONG


@pytest.fixture
def muni(db):
    return Municipality.objects.create(name="Demo", province="BA")


@pytest.fixture
def auditor(db):
    return User.objects.create_user(username="audit", password="x", role=ROLE_AUDITOR)


@pytest.fixture
def operator(db, muni):
    return User.objects.create_user(
        username="op", password="x", role=ROLE_OPERADOR, municipality=muni
    )


@pytest.fixture
def ong(db):
    return ONG.objects.create(name="ONG Demo")


@pytest.fixture
def locality(db):
    province = Province.objects.create(georef_id="06", name="Buenos Aires")
    return Locality.objects.create(georef_id="0644103015", name="La Plata", province=province)


@pytest.fixture
def fixture_data(muni, operator, ong, locality):
    e1 = Emergency.objects.create(
        municipality=muni,
        operator=operator,
        disaster_type="inundacion",
        severity="high",
        locality=locality,
        status=EmergencyStatus.REGISTERED,
    )
    Emergency.objects.create(
        municipality=muni,
        operator=operator,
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
        submitted_by=operator,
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
