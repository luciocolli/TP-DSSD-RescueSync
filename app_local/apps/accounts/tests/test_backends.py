"""BonitaAuthBackend with BonitaClient patched at the module where it is used."""

from unittest.mock import MagicMock, patch

import pytest
from django.test import RequestFactory

from apps.accounts.backends import BONITA_ROLE_MAP, BonitaAuthBackend
from apps.accounts.models import Municipality, User
from apps.accounts.rbac import ROLE_AUDITOR, ROLE_COORDINADOR

pytestmark = pytest.mark.django_db

PATCH_TARGET = "apps.accounts.backends.BonitaClient"


def _fake_bonita(memberships=None, user_id="42", side_effect=None):
    """Return (patched class mock, inner client mock)."""
    inner = MagicMock()
    inner.get_current_user_id.return_value = user_id
    inner.get_user_memberships.return_value = memberships if memberships is not None else []
    cls = MagicMock(side_effect=side_effect)
    cls.return_value.__enter__.return_value = inner
    return cls, inner


def _membership(role_name):
    return [{"role_id": {"name": role_name}}]


def _request():
    request = RequestFactory().post("/accounts/login/")
    request.session = {}
    return request


@pytest.mark.parametrize("username,password", [("", "x"), ("u", ""), (None, None), ("", "")])
def test_empty_credentials_return_none_without_calling_bonita(username, password):
    cls, _ = _fake_bonita()
    with patch(PATCH_TARGET, cls):
        assert BonitaAuthBackend().authenticate(None, username=username, password=password) is None
    cls.assert_not_called()


@pytest.mark.parametrize("bonita_role,django_role", sorted(BONITA_ROLE_MAP.items()))
def test_role_mapping(bonita_role, django_role):
    cls, _ = _fake_bonita(_membership(bonita_role))
    with patch(PATCH_TARGET, cls):
        user = BonitaAuthBackend().authenticate(None, username="bu", password="pw")
    assert user.role == django_role


def test_role_mapping_is_case_insensitive():
    cls, _ = _fake_bonita(_membership("Coordinador_Regional"))
    with patch(PATCH_TARGET, cls):
        user = BonitaAuthBackend().authenticate(None, username="bu", password="pw")
    assert user.role == ROLE_COORDINADOR


@pytest.mark.parametrize("memberships", [_membership("something_else"), [], None])
def test_unknown_or_missing_role_becomes_auditor(memberships):
    cls, _ = _fake_bonita(memberships)
    with patch(PATCH_TARGET, cls):
        user = BonitaAuthBackend().authenticate(None, username="bu", password="pw")
    assert user.role == ROLE_AUDITOR


def test_passes_credentials_to_client_and_uses_user_id():
    cls, inner = _fake_bonita(_membership("auditor"), user_id="77")
    with patch(PATCH_TARGET, cls):
        BonitaAuthBackend().authenticate(None, username="bu", password="pw")
    cls.assert_called_once_with(username="bu", password="pw")
    inner.get_user_memberships.assert_called_once_with("77")


def test_assigns_default_municipality_to_new_user():
    cls, _ = _fake_bonita(_membership("operador_municipal"))
    with patch(PATCH_TARGET, cls):
        user = BonitaAuthBackend().authenticate(None, username="bu", password="pw")
    assert user.municipality.name == "La Plata"
    assert Municipality.objects.filter(name="La Plata").count() == 1


def test_keeps_existing_municipality(muni):
    User.objects.create_user(username="bu", password="x", role=ROLE_AUDITOR, municipality=muni)
    cls, _ = _fake_bonita(_membership("operador_municipal"))
    with patch(PATCH_TARGET, cls):
        user = BonitaAuthBackend().authenticate(None, username="bu", password="pw")
    assert user.municipality == muni
    assert not Municipality.objects.filter(name="La Plata").exists()


def test_existing_user_is_updated_not_duplicated():
    existing = User.objects.create_user(
        username="bu", password="x", role=ROLE_AUDITOR, is_active=False
    )
    cls, _ = _fake_bonita(_membership("coordinador_regional"))
    with patch(PATCH_TARGET, cls):
        user = BonitaAuthBackend().authenticate(None, username="bu", password="pw")
    assert user.pk == existing.pk
    assert User.objects.filter(username="bu").count() == 1
    assert user.role == ROLE_COORDINADOR
    assert user.is_active is True


def test_stores_bonita_credentials_in_session():
    cls, _ = _fake_bonita(_membership("auditor"))
    request = _request()
    with patch(PATCH_TARGET, cls):
        BonitaAuthBackend().authenticate(request, username="bu", password="pw")
    assert request.session == {"bonita_username": "bu", "bonita_password": "pw"}


def test_no_request_means_no_session_write():
    cls, _ = _fake_bonita(_membership("auditor"))
    with patch(PATCH_TARGET, cls):
        assert BonitaAuthBackend().authenticate(None, username="bu", password="pw") is not None


def test_bonita_failure_returns_none_and_creates_no_user():
    cls, inner = _fake_bonita()
    inner.get_current_user_id.side_effect = RuntimeError("login failed")
    with patch(PATCH_TARGET, cls):
        assert BonitaAuthBackend().authenticate(None, username="bu", password="bad") is None
    assert not User.objects.filter(username="bu").exists()


def test_client_construction_failure_returns_none():
    cls, _ = _fake_bonita(side_effect=ConnectionError("down"))
    with patch(PATCH_TARGET, cls):
        assert BonitaAuthBackend().authenticate(None, username="bu", password="pw") is None
