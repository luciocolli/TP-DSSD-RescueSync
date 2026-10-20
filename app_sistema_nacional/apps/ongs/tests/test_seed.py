"""seed_nacional superuser from DJANGO_SUPERUSER_* (Render's free plan has no shell)."""

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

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
