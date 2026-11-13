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


def test_api_is_read_only(operador, locality):
    # Emergencies are created from the web form, which also starts the Bonita case.
    response = _api(operador).post(
        LIST_URL,
        {"disaster_type": "inundacion", "severity": "high", "locality": locality.pk},
        format="json",
    )
    assert response.status_code == 405


def test_ong_representative_cannot_delete_emergency(rep_ong, emergency):
    response = _api(rep_ong).delete(f"{LIST_URL}{emergency.pk}/")
    assert response.status_code == 403


def test_ong_representative_cannot_list_emergencies(rep_ong, emergency):
    assert _api(rep_ong).get(LIST_URL).status_code == 403


def test_operator_only_sees_own_municipality(operador, make_emergency, other_muni):
    own = make_emergency()
    make_emergency(municipality=other_muni)
    response = _api(operador).get(LIST_URL)
    payload = response.json()
    rows = payload["results"] if isinstance(payload, dict) else payload
    assert [row["id"] for row in rows] == [own.pk]
    assert _api(operador).get(f"{LIST_URL}{own.pk + 1}/").status_code == 404


def test_coordinator_sees_every_municipality(coordinador, make_emergency, other_muni):
    make_emergency()
    make_emergency(municipality=other_muni)
    payload = _api(coordinador).get(LIST_URL).json()
    rows = payload["results"] if isinstance(payload, dict) else payload
    assert len(rows) == 2
