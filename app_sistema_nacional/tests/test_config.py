"""Project-level checks: system checks, migrations, admin smoke tests and Swagger."""

import pytest
from django.contrib import admin
from django.core.management import call_command
from django.urls import reverse

from apps.commitments.models import Commitment

pytestmark = pytest.mark.django_db


def test_django_system_checks_pass():
    call_command("check")


def test_no_pending_migrations():
    call_command("makemigrations", "--check", "--dry-run")


@pytest.mark.parametrize("path", ["/api/docs/", "/api/schema/"])
def test_swagger_is_served_with_debug_off(client, settings, path):
    settings.DEBUG = False
    assert client.get(path).status_code == 200


def test_root_redirects_to_swagger(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response["Location"] == "/api/docs/"


def test_schema_documents_bearer_auth_and_all_groups(client):
    schema = client.get("/api/schema/", HTTP_ACCEPT="application/json").json()
    assert "jwtAuth" in schema["components"]["securitySchemes"]
    for path in [
        "/api/auth/login/",
        "/api/auth/token/",
        "/api/ongs/register/",
        "/api/ongs/",
        "/api/certifications/",
        "/api/resources/availability/",
        "/api/validations/",
        "/api/emergencies/{emergency_id}/commitments/",
        "/api/emergencies/{emergency_id}/release/",
    ]:
        assert path in schema["paths"]


@pytest.fixture
def populated(make_ong):
    ong = make_ong("A", certs={"agua": "basic"}, stock={"agua": 10})
    Commitment.objects.create(emergency_id=1, offer_id=1, resource=ong.resources.get(), quantity=1)


REGISTERED_MODELS = sorted(
    admin.site._registry, key=lambda m: (m._meta.app_label, m._meta.model_name)
)


@pytest.mark.parametrize(
    "model", REGISTERED_MODELS, ids=lambda m: f"{m._meta.app_label}.{m._meta.model_name}"
)
def test_admin_changelist_and_add_pages_render(client, django_user_model, populated, model):
    client.force_login(django_user_model.objects.create_superuser("root", "r@x.org", "x"))
    prefix = f"admin:{model._meta.app_label}_{model._meta.model_name}"
    assert client.get(reverse(f"{prefix}_changelist")).status_code == 200
    assert client.get(reverse(f"{prefix}_add")).status_code == 200


def test_admin_enable_action(client, django_user_model, make_ong):
    ong = make_ong("A", enabled=False)
    client.force_login(django_user_model.objects.create_superuser("root", "r@x.org", "x"))
    response = client.post(
        reverse("admin:ongs_ong_changelist"), {"action": "enable", "_selected_action": [ong.pk]}
    )
    assert response.status_code == 302
    ong.refresh_from_db()
    assert ong.is_enabled is True
