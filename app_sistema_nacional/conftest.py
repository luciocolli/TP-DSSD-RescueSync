"""Shared pytest fixtures.

Conventions: authenticate with ``api_as(user)`` (``force_authenticate``); never go through
the login endpoints except in the auth tests themselves.
"""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.ongs.models import ONG, Certification, Resource
from apps.ongs.permissions import SYSTEM_GROUP

User = get_user_model()


@pytest.fixture(autouse=True)
def fast_password_hasher(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture(autouse=True)
def clear_throttle_cache():
    cache.clear()


@pytest.fixture(autouse=True)
def plain_static_storage(settings):
    """The manifest storage needs collectstatic; tests render admin pages without it."""
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture
def make_ong(db):
    """Factory: ``make_ong(tax_id, certs={"agua": "basic"}, stock={"agua": 100}, enabled=True)``."""

    def _make(tax_id, certs=None, stock=None, enabled=True, name=None):
        ong = ONG.objects.create(tax_id=tax_id, name=name or f"ONG {tax_id}", is_enabled=enabled)
        for resource_type, level in (certs or {}).items():
            Certification.objects.create(ong=ong, resource_type=resource_type, level=level)
        for resource_type, total in (stock or {}).items():
            Resource.objects.create(ong=ong, resource_type=resource_type, total_quantity=total)
        return ong

    return _make


@pytest.fixture
def system_user(db):
    user = User.objects.create_user(username="bonita", password="secret-pass-1")
    user.groups.add(Group.objects.get_or_create(name=SYSTEM_GROUP)[0])
    return user


@pytest.fixture
def ong_user(db):
    return User.objects.create_user(username="ong-user", password="secret-pass-1")


@pytest.fixture
def superuser(db):
    return User.objects.create_superuser("admin-nacional", "", "secret-pass-1")


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def api_as(api_client):
    """Factory: ``api_as(user)`` -> APIClient force-authenticated as ``user``."""

    def _client(user):
        api_client.force_authenticate(user)
        return api_client

    return _client


@pytest.fixture
def system_client(api_as, system_user):
    return api_as(system_user)
