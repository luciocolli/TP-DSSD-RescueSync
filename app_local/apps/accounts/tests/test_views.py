"""Login, logout, signup and the role-aware post-login redirect."""

from unittest.mock import MagicMock, patch

import pytest
from django.urls import reverse

from apps.accounts.forms import SignupForm
from apps.accounts.models import User
from apps.accounts.rbac import ROLE_AUDITOR, ROLE_COORDINADOR, ROLE_ONG, ROLE_OPERADOR

pytestmark = pytest.mark.django_db


def test_login_page_renders_for_anonymous(client):
    response = client.get(reverse("accounts:login"))
    assert response.status_code == 200
    assert "form" in response.context


def test_authenticated_user_is_redirected_away_from_login(client_as, auditor):
    response = client_as(auditor).get(reverse("accounts:login"))
    assert response.status_code == 302
    assert response.url == reverse("accounts:post_login_redirect")


def test_login_post_with_bonita_credentials_redirects(client):
    fake_client = MagicMock()
    fake_client.get_current_user_id.return_value = "5"
    fake_client.get_user_memberships.return_value = [{"role_id": {"name": "auditor"}}]
    fake_cls = MagicMock()
    fake_cls.return_value.__enter__.return_value = fake_client
    with patch("apps.accounts.backends.BonitaClient", fake_cls):
        response = client.post(
            reverse("accounts:login"), {"username": "bonita.user", "password": "secret"}
        )
    assert response.status_code == 302
    assert response.url == reverse("accounts:post_login_redirect")
    assert User.objects.get(username="bonita.user").role == ROLE_AUDITOR


def test_login_post_with_invalid_credentials_stays_on_form(client):
    fake_cls = MagicMock(side_effect=Exception("Bonita down"))
    with patch("apps.accounts.backends.BonitaClient", fake_cls):
        response = client.post(reverse("accounts:login"), {"username": "nobody", "password": "bad"})
    assert response.status_code == 200
    assert response.context["form"].errors


def test_logout_post_redirects_to_login(client_as, auditor):
    client = client_as(auditor)
    response = client.post(reverse("accounts:logout"))
    assert response.status_code == 302
    assert response.url == reverse("accounts:login")
    # Session is gone: a protected page redirects to login again.
    assert client.get(reverse("dashboard:home")).status_code == 302


@pytest.mark.parametrize(
    "role,target",
    [
        (ROLE_COORDINADOR, "emergencies:list"),
        (ROLE_OPERADOR, "emergencies:list"),
        (ROLE_ONG, "offers:list"),
        (ROLE_AUDITOR, "dashboard:home"),
    ],
)
def test_post_login_redirect_by_role(client_as, make_user, ong, role, target):
    user = make_user(role, ong=ong if role == ROLE_ONG else None)
    response = client_as(user).get(reverse("accounts:post_login_redirect"))
    assert response.status_code == 302
    assert response.url == reverse(target)


# ---- signup ----


def _signup_data(**overrides):
    data = {
        "username": "newuser",
        "email": "new@example.com",
        "role": ROLE_OPERADOR,
        "password1": "Str0ng-pass-123",
        "password2": "Str0ng-pass-123",
    }
    data.update(overrides)
    return data


def test_signup_page_renders(client):
    assert client.get(reverse("accounts:signup")).status_code == 200


def test_signup_form_accepts_valid_data():
    form = SignupForm(_signup_data())
    assert form.is_valid(), form.errors


def test_signup_form_representative_without_ong_is_invalid():
    form = SignupForm(_signup_data(role=ROLE_ONG))
    assert not form.is_valid()
    assert "ong" in form.errors


def test_signup_form_representative_with_ong_is_valid(ong):
    form = SignupForm(_signup_data(role=ROLE_ONG, ong=ong.pk))
    assert form.is_valid(), form.errors


def test_signup_post_representative_without_ong_shows_error_and_creates_nothing(client):
    response = client.post(reverse("accounts:signup"), _signup_data(role=ROLE_ONG))
    assert response.status_code == 200
    assert "ong" in response.context["form"].errors
    assert not User.objects.filter(username="newuser").exists()


@pytest.mark.xfail(
    strict=True,
    reason="BUG: signup() calls login() without a backend, which raises ValueError "
    "because two AUTHENTICATION_BACKENDS are configured",
)
def test_signup_happy_path_creates_user_and_redirects(client):
    response = client.post(reverse("accounts:signup"), _signup_data())
    assert response.status_code == 302
    assert User.objects.filter(username="newuser").exists()


@pytest.mark.xfail(
    strict=True,
    reason="BUG: public signup lets anyone self-assign a privileged role "
    "(centro_coordinador, auditor)",
)
@pytest.mark.parametrize("role", [ROLE_COORDINADOR, ROLE_AUDITOR])
def test_signup_must_not_allow_privileged_roles(client, role):
    client.raise_request_exception = False
    client.post(reverse("accounts:signup"), _signup_data(role=role))
    assert not User.objects.filter(username="newuser", role=role).exists()
