"""Tests for the debug-only user switcher in the navbar."""

import pytest
from django.test import RequestFactory, override_settings
from django.urls import reverse

from apps.accounts.context_processors import role_flags
from apps.accounts.models import Municipality, User
from apps.accounts.rbac import (
    ROLE_AUDITOR,
    ROLE_COORDINADOR,
    ROLE_ONG,
    ROLE_OPERADOR,
)


@pytest.fixture
def op_muni(db):
    return Municipality.objects.create(name="Demo Muni", province="Demo")


@pytest.fixture
def users(op_muni):
    a = User.objects.create_user(username="alpha", password="x", role=ROLE_COORDINADOR)
    b = User.objects.create_user(
        username="bravo", password="x", role=ROLE_OPERADOR, municipality=op_muni
    )
    c = User.objects.create_user(username="charlie", password="x", role=ROLE_ONG)
    d = User.objects.create_user(username="delta", password="x", role=ROLE_AUDITOR)
    return [a, b, c, d]


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_switch_user_changes_session(client, users):
    target = users[1]  # bravo
    client.force_login(users[0])
    response = client.post(reverse("accounts:switch_user", args=[target.id]))
    assert response.status_code == 302
    # Session reflects the impersonated user.
    from django.contrib.auth import get_user

    rf = RequestFactory()
    request = rf.get("/")
    request.session = client.session
    assert get_user(request).pk == target.pk


@pytest.mark.django_db
@override_settings(DEBUG=False)
def test_switch_user_blocked_when_debug_false(client, users):
    client.force_login(users[0])
    response = client.post(reverse("accounts:switch_user", args=[users[1].id]))
    assert response.status_code == 404


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_switch_user_requires_post(client, users):
    client.force_login(users[0])
    response = client.get(reverse("accounts:switch_user", args=[users[1].id]))
    assert response.status_code == 302  # redirect home, not a session change


@pytest.mark.django_db
@override_settings(DEBUG=False)
def test_context_processor_hides_users_when_debug_off(users):
    rf = RequestFactory()
    request = rf.get("/")
    request.user = users[0]
    ctx = role_flags(request)
    assert ctx["debug"] is False
    assert ctx["available_users"] == []


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_context_processor_groups_users_by_role(users):
    rf = RequestFactory()
    request = rf.get("/")
    request.user = users[0]
    ctx = role_flags(request)
    assert ctx["debug"] is True
    grouped = dict(ctx["available_users"])
    assert set(grouped["Centro Coordinador Regional"]) == {users[0]}
    assert set(grouped["Operador Municipal"]) == {users[1]}
    assert set(grouped["Representante de ONG"]) == {users[2]}
    assert set(grouped["Auditor / Directivo"]) == {users[3]}
