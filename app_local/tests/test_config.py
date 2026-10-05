"""Project-level checks: root redirect, token auth, admin smoke test and migrations."""

from unittest.mock import patch

import pytest
from django.contrib import admin
from django.core.management import call_command
from django.urls import reverse
from rest_framework.authtoken.models import Token

from apps.bonita.models import ProcessInstance
from apps.offers.models import OfferVersion
from apps.organizations.models import Certification, InventoryItem

pytestmark = pytest.mark.django_db


def test_root_redirects_to_dashboard(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response.url == "/dashboard/"


# ---- token endpoint (Bonita is down: ModelBackend fallback authenticates) ----


@pytest.fixture
def bonita_down():
    with patch("apps.accounts.backends.BonitaClient", side_effect=ConnectionError("down")):
        yield


def test_obtain_token_returns_token_for_valid_local_credentials(client, auditor, bonita_down):
    response = client.post(reverse("api:obtain-token"), {"username": "auditor", "password": "x"})
    assert response.status_code == 200
    assert response.json()["token"] == Token.objects.get(user=auditor).key


def test_obtain_token_rejects_wrong_password(client, auditor, bonita_down):
    response = client.post(
        reverse("api:obtain-token"), {"username": "auditor", "password": "wrong"}
    )
    assert response.status_code == 400
    assert not Token.objects.exists()


def test_obtain_token_requires_credentials(client, bonita_down):
    assert client.post(reverse("api:obtain-token"), {}).status_code == 400


def test_schema_endpoints_are_not_exposed_when_debug_is_off(client):
    assert client.get("/api/schema/").status_code == 404


# ---- admin smoke test ----


@pytest.fixture
def populated(offer, other_ong, rep_ong):
    """One row for each interesting model so changelists render real rows."""
    ProcessInstance.objects.create(emergency=offer.lot.emergency, bonita_case_id="1")
    OfferVersion.objects.create(offer=offer, version_number=1, snapshot={}, changed_by=rep_ong)
    Certification.objects.create(ong=offer.ong, certification_type="Rescate")
    InventoryItem.objects.create(ong=offer.ong, resource_type="agua")
    offer.partner_ongs.add(other_ong)


REGISTERED_MODELS = sorted(
    admin.site._registry, key=lambda m: (m._meta.app_label, m._meta.model_name)
)


@pytest.mark.parametrize(
    "model", REGISTERED_MODELS, ids=lambda m: f"{m._meta.app_label}.{m._meta.model_name}"
)
def test_admin_changelist_and_add_pages_render(client_as, superuser, populated, model):
    client = client_as(superuser)
    prefix = f"admin:{model._meta.app_label}_{model._meta.model_name}"
    assert client.get(reverse(f"{prefix}_changelist")).status_code == 200
    assert client.get(reverse(f"{prefix}_add")).status_code == 200


def test_admin_requires_staff(client_as, auditor):
    response = client_as(auditor).get(reverse("admin:index"))
    assert response.status_code == 302
    assert "/admin/login/" in response.url


# ---- system checks ----


def test_django_system_checks_pass():
    call_command("check")


def test_no_pending_migrations():
    call_command("makemigrations", "--check", "--dry-run")
