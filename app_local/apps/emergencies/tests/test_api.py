"""EmergencyViewSet (REST API)."""

import pytest
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

LIST_URL = "/api/emergencies/"


def _api(user=None):
    client = APIClient()
    client.raise_request_exception = False
    if user is not None:
        client.force_authenticate(user=user)
    return client


def test_list_requires_authentication(emergency):
    assert _api().get(LIST_URL).status_code in (401, 403)


def test_list_returns_emergencies(operador, emergency):
    response = _api(operador).get(LIST_URL)
    assert response.status_code == 200
    payload = response.json()
    rows = payload["results"] if isinstance(payload, dict) else payload
    assert [row["id"] for row in rows] == [emergency.pk]


def test_retrieve_shape_includes_zone_and_lots(operador, lot):
    emergency = lot.emergency
    response = _api(operador).get(f"{LIST_URL}{emergency.pk}/")
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {
        "id",
        "municipality",
        "municipality_name",
        "disaster_type",
        "severity",
        "locality",
        "zone",
        "description",
        "status",
        "convocatoria_window_minutes",
        "lots",
    }
    assert data["zone"] == "La Plata, Buenos Aires"
    assert data["municipality_name"] == "Demo"
    assert [row["id"] for row in data["lots"]] == [lot.pk]


def test_retrieve_unknown_is_404(operador):
    assert _api(operador).get(f"{LIST_URL}9999/").status_code == 404


def test_token_authentication_works(operador, emergency):
    from rest_framework.authtoken.models import Token

    token = Token.objects.create(user=operador)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    assert client.get(LIST_URL).status_code == 200


@pytest.mark.xfail(
    strict=True,
    reason="BUG: POST /api/emergencies/ does not set municipality/operator "
    "(both are required columns), so it fails with IntegrityError (500)",
)
def test_post_sets_municipality_and_operator(operador, locality):
    response = _api(operador).post(
        LIST_URL,
        {
            "disaster_type": "inundacion",
            "severity": "high",
            "locality": locality.pk,
            "description": "x",
        },
        format="json",
    )
    assert response.status_code == 201
    assert response.json()["municipality"] == operador.municipality_id


@pytest.mark.xfail(
    strict=True,
    reason="BUG: EmergencyViewSet has no role gating: any authenticated user "
    "(for example an ONG representative) can delete emergencies",
)
def test_ong_representative_cannot_delete_emergency(rep_ong, emergency):
    response = _api(rep_ong).delete(f"{LIST_URL}{emergency.pk}/")
    assert response.status_code == 403
