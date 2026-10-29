from urllib.parse import urlencode

import pytest
from django.conf import settings

pytestmark = pytest.mark.django_db

TOKEN = "/api/auth/token/"
LOGIN = "/api/auth/login/"


FORM = "application/x-www-form-urlencoded"


def post_token(client, data):
    return client.post(TOKEN, urlencode(data), content_type=FORM)


def form(**overrides):
    data = {
        "grant_type": "client_credentials",
        "client_id": "bonita",
        "client_secret": "secret-pass-1",
    }
    data.update(overrides)
    return data


def test_token_shape(api_client, system_user):
    response = post_token(api_client, form())
    assert response.status_code == 200
    data = response.json()
    assert data["token_type"] == "Bearer"
    assert data["expires_in"] == int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds())
    assert data["access_token"]


def test_token_is_usable_as_bearer(api_client, system_user):
    token = post_token(api_client, form()).json()["access_token"]
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    assert api_client.get("/api/ongs/").status_code == 200


def test_token_bad_credentials(api_client, system_user):
    response = post_token(api_client, form(client_secret="wrong"))
    assert response.status_code == 401
    assert response.json() == {"error": "invalid_client"}


def test_token_requires_system_group(api_client, ong_user):
    response = post_token(api_client, form(client_id="ong-user"))
    assert response.status_code == 401


def test_token_unsupported_grant_type(api_client, system_user):
    response = post_token(api_client, form(grant_type="password"))
    assert response.status_code == 400
    assert response.json() == {"error": "unsupported_grant_type"}


def test_login_superuser_gets_access_only(api_client, superuser):
    response = api_client.post(LOGIN, {"username": "admin-nacional", "password": "secret-pass-1"})
    assert response.status_code == 200
    assert response.json().keys() == {"access"}
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.json()['access']}")
    assert api_client.get("/api/ongs/").status_code == 200


@pytest.mark.parametrize("user_fixture", ["system_user", "ong_user"])
def test_login_rejects_non_superusers(api_client, request, user_fixture):
    user = request.getfixturevalue(user_fixture)
    response = api_client.post(LOGIN, {"username": user.username, "password": "secret-pass-1"})
    invalid = api_client.post(LOGIN, {"username": "nobody", "password": "secret-pass-1"})
    assert response.status_code == invalid.status_code == 401
    # Same body as bad credentials: the response does not reveal that the account exists.
    assert response.json()["detail"] == invalid.json()["detail"]


def test_login_bad_credentials(api_client, superuser):
    response = api_client.post(LOGIN, {"username": "admin-nacional", "password": "wrong"})
    assert response.status_code == 401


def test_refresh_endpoint_is_gone(api_client):
    assert api_client.post("/api/auth/refresh/", {"refresh": "x"}).status_code == 404


def test_catalog_requires_token(api_client):
    assert api_client.get("/api/ongs/").status_code == 401


def test_token_json_array_body_is_not_a_server_error(api_client, system_user):
    response = api_client.post(TOKEN, [1, 2], format="json")
    assert response.status_code < 500


def test_token_is_throttled(api_client, system_user, settings):
    from rest_framework.throttling import ScopedRateThrottle

    ScopedRateThrottle.THROTTLE_RATES = {**ScopedRateThrottle.THROTTLE_RATES, "auth": "2/min"}
    try:
        codes = [post_token(api_client, form(client_secret="x")).status_code for _ in range(3)]
    finally:
        ScopedRateThrottle.THROTTLE_RATES = {**ScopedRateThrottle.THROTTLE_RATES, "auth": "30/min"}
    assert codes == [401, 401, 429]
