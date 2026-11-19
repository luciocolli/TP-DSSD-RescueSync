"""seed_nacional superuser from DJANGO_SUPERUSER_* (Render's free plan has no shell)."""

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

from apps.commitments.models import Commitment
from apps.ongs.management.commands.seed_nacional import CERTIFICATIONS, INVENTORY, ONGS
from apps.ongs.models import ONG, Certification, Resource

pytestmark = pytest.mark.django_db

User = get_user_model()


@pytest.fixture
def superuser_env(monkeypatch):
    """Factory: ``superuser_env(password)`` sets the env vars; the local .env may set them too."""

    def _set(password="admin-pass-1", email="admin@nacional.gob.ar"):
        monkeypatch.setenv("DJANGO_SUPERUSER_USERNAME", "admin")
        monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", password)
        monkeypatch.setenv("DJANGO_SUPERUSER_EMAIL", email)

    return _set


def test_seed_skips_superuser_without_env(monkeypatch):
    for name in ("DJANGO_SUPERUSER_USERNAME", "DJANGO_SUPERUSER_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    call_command("seed_nacional")
    assert not User.objects.filter(is_superuser=True).exists()


def test_seed_creates_superuser_from_env(superuser_env):
    superuser_env()
    call_command("seed_nacional")
    user = User.objects.get(username="admin")
    assert user.is_superuser and user.is_staff
    assert user.email == "admin@nacional.gob.ar"
    assert user.check_password("admin-pass-1")


def test_seed_updates_superuser_password_from_env(superuser_env):
    superuser_env()
    call_command("seed_nacional")
    superuser_env(password="rotated-pass-2")
    call_command("seed_nacional")
    assert User.objects.filter(username="admin").count() == 1
    assert User.objects.get(username="admin").check_password("rotated-pass-2")


def test_seed_never_promotes_an_existing_user(superuser_env):
    User.objects.create_user(username="admin", password="ong-pass-1")
    superuser_env()
    call_command("seed_nacional")
    user = User.objects.get(username="admin")
    assert not user.is_superuser and not user.is_staff
    assert user.check_password("ong-pass-1")


# ---- --reset ----


def _dirty_demo_data():
    """What Render keeps between demos: commitments, used stock, a disabled ONG, odd certs."""
    call_command("seed_nacional")
    caritas = ONG.objects.get(tax_id="30-23456789-0")
    water = caritas.resources.get(resource_type="agua")
    water.committed_quantity = 4000
    water.save()
    Commitment.objects.create(emergency_id=7, offer_id=3, resource=water, quantity=4000)
    caritas.certifications.filter(resource_type="agua").update(level="basic")
    caritas.certifications.create(resource_type="medicos", level="advanced")
    ONG.objects.filter(tax_id="30-12345678-9").update(is_enabled=False)


def _assert_seed_values():
    assert not Commitment.objects.exists()
    assert ONG.objects.filter(is_enabled=True).count() == len(ONGS)
    stock = {
        (r.ong.tax_id, r.resource_type): (r.total_quantity, r.committed_quantity)
        for r in Resource.objects.select_related("ong")
    }
    assert stock == {(t, rt): (total, 0) for t, rt, total in INVENTORY}
    certs = {(c.ong.tax_id, c.resource_type, c.level) for c in Certification.objects.all()}
    assert certs == set(CERTIFICATIONS)


def test_seed_without_reset_keeps_existing_state():
    _dirty_demo_data()
    call_command("seed_nacional")
    assert Commitment.objects.count() == 1
    assert (
        Resource.objects.get(resource_type="agua", ong__tax_id="30-23456789-0").committed_quantity
        == 4000
    )


def test_seed_reset_restores_demo_data():
    _dirty_demo_data()
    call_command("seed_nacional", "--reset")
    _assert_seed_values()


def test_seed_reset_from_env(monkeypatch):
    _dirty_demo_data()
    monkeypatch.setenv("SEED_RESET", "true")
    call_command("seed_nacional")
    _assert_seed_values()


def test_admin_reset_action(client):
    _dirty_demo_data()
    client.force_login(User.objects.create_superuser("root", "r@x.org", "x"))
    ong = ONG.objects.first()
    response = client.post(
        reverse("admin:ongs_ong_changelist"),
        {"action": "reset_demo", "_selected_action": [ong.pk]},
    )
    assert response.status_code == 302
    _assert_seed_values()
