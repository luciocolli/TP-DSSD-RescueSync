"""Emergency list/create/detail and lot creation views."""

import json
from unittest.mock import patch

import pytest
from django.contrib import messages
from django.urls import reverse

from apps.bonita.client import BonitaError
from apps.emergencies.models import Emergency, EmergencyStatus, Lot

pytestmark = pytest.mark.django_db

START = "apps.emergencies.views.start_emergency_process"
ADVANCE = "apps.emergencies.views.advance_lot_publication"


def _msgs(response):
    return [(m.level, str(m)) for m in messages.get_messages(response.wsgi_request)]


# ---- list ----


def test_list_operador_sees_only_own_municipality(client_as, operador, make_emergency, other_muni):
    mine = make_emergency()
    make_emergency(municipality=other_muni)
    response = client_as(operador).get(reverse("emergencies:list"))
    assert response.status_code == 200
    assert list(response.context["emergencies"]) == [mine]


@pytest.mark.parametrize("role_fixture", ["coordinador", "auditor"])
def test_list_coordinador_and_auditor_see_all(
    request, client_as, role_fixture, make_emergency, other_muni
):
    a = make_emergency()
    b = make_emergency(municipality=other_muni)
    user = request.getfixturevalue(role_fixture)
    response = client_as(user).get(reverse("emergencies:list"))
    assert response.status_code == 200
    assert set(response.context["emergencies"]) == {a, b}


def test_list_forbidden_for_ong_representative(client_as, rep_ong):
    assert client_as(rep_ong).get(reverse("emergencies:list")).status_code == 403


def test_list_redirects_anonymous(client):
    response = client.get(reverse("emergencies:list"))
    assert response.status_code == 302
    assert response.url.startswith(reverse("accounts:login"))


# ---- create ----


def _create_payload(province, locality, **extra):
    data = {
        "disaster_type": "inundacion",
        "severity": "high",
        "province": province.pk,
        "locality": locality.pk,
        "description": "Rio desbordado",
        "convocatoria_window_minutes": 30,
    }
    data.update(extra)
    return data


def test_create_form_renders_for_operador(client_as, operador):
    response = client_as(operador).get(reverse("emergencies:create"))
    assert response.status_code == 200
    assert "form" in response.context


@pytest.mark.parametrize("role_fixture", ["coordinador", "auditor", "rep_ong"])
def test_create_forbidden_for_other_roles(request, client_as, role_fixture):
    user = request.getfixturevalue(role_fixture)
    assert client_as(user).get(reverse("emergencies:create")).status_code == 403


def test_create_sets_operator_municipality_and_starts_bonita(
    client_as, operador, province, locality
):
    client = client_as(operador)
    session = client.session
    session["bonita_username"] = "bonita.user"
    session["bonita_password"] = "secret"
    session.save()
    with patch(START) as start:
        response = client.post(reverse("emergencies:create"), _create_payload(province, locality))
    emergency = Emergency.objects.get()
    assert response.status_code == 302
    assert response.url == emergency.get_absolute_url()
    assert emergency.operator == operador
    assert emergency.municipality == operador.municipality
    assert emergency.status == EmergencyStatus.REGISTERED
    start.assert_called_once_with(emergency, username="bonita.user", password="secret")


def test_create_with_invalid_form_does_not_call_bonita(client_as, operador, province, locality):
    with patch(START) as start:
        response = client_as(operador).post(
            reverse("emergencies:create"), _create_payload(province, locality, severity="nope")
        )
    assert response.status_code == 200
    assert not Emergency.objects.exists()
    start.assert_not_called()


def test_create_survives_bonita_failure_with_warning(client_as, operador, province, locality):
    with patch(START, side_effect=BonitaError("boom")):
        response = client_as(operador).post(
            reverse("emergencies:create"), _create_payload(province, locality)
        )
    assert response.status_code == 302
    assert Emergency.objects.count() == 1
    levels = {level for level, _ in _msgs(response)}
    assert messages.WARNING in levels
    assert messages.SUCCESS in levels


@pytest.mark.xfail(
    strict=True,
    reason="BUG: emergency_create assigns municipality=None for an operator without "
    "municipality, which fails with IntegrityError (500)",
)
def test_create_by_operator_without_municipality_is_handled(
    client_as, make_user, province, locality
):
    user = make_user("operador_municipal", username="no_muni")
    client = client_as(user)
    client.raise_request_exception = False
    with patch(START):
        response = client.post(reverse("emergencies:create"), _create_payload(province, locality))
    assert response.status_code < 500


# ---- detail ----


@pytest.mark.parametrize("role_fixture", ["operador", "coordinador", "auditor"])
def test_detail_ok_for_allowed_roles(request, client_as, role_fixture, emergency):
    user = request.getfixturevalue(role_fixture)
    response = client_as(user).get(emergency.get_absolute_url())
    assert response.status_code == 200
    assert response.context["emergency"] == emergency


def test_detail_forbidden_for_ong_representative(client_as, rep_ong, emergency):
    assert client_as(rep_ong).get(emergency.get_absolute_url()).status_code == 403


def test_detail_unknown_emergency_is_404(client_as, coordinador):
    assert client_as(coordinador).get(reverse("emergencies:detail", args=[9999])).status_code == 404


@pytest.mark.xfail(
    strict=True,
    reason="BUG: an operator can read emergencies of another municipality "
    "(list is scoped, detail is not)",
)
def test_detail_hides_other_municipality_from_operator(
    client_as, operador, make_emergency, other_muni
):
    foreign = make_emergency(municipality=other_muni)
    assert client_as(operador).get(foreign.get_absolute_url()).status_code in (403, 404)


# ---- lot_create ----


def _lots_payload(*lots):
    return {"lotes_data": json.dumps(list(lots))}


GOOD_LOT = {"resource_type": "agua", "quantity_required": 100, "notes": "n"}
OTHER_LOT = {"resource_type": "mantas", "quantity_required": 50}
BAD_LOT = {"resource_type": "bogus", "quantity_required": 5}


def test_lot_create_get_renders_for_coordinador(client_as, coordinador, emergency):
    response = client_as(coordinador).get(reverse("emergencies:lot_create", args=[emergency.pk]))
    assert response.status_code == 200
    assert response.context["emergency"] == emergency


def test_lot_create_valid_lots_publish_and_advance_bonita(client_as, coordinador, emergency):
    client = client_as(coordinador)
    session = client.session
    session["bonita_username"] = "coord"
    session["bonita_password"] = "pw"
    session.save()
    with patch(ADVANCE) as advance:
        response = client.post(
            reverse("emergencies:lot_create", args=[emergency.pk]),
            _lots_payload(GOOD_LOT, OTHER_LOT),
        )
    emergency.refresh_from_db()
    assert response.status_code == 302
    assert response.url == emergency.get_absolute_url()
    assert Lot.objects.filter(emergency=emergency).count() == 2
    assert emergency.status == EmergencyStatus.LOTS_PUBLISHED
    advance.assert_called_once_with(emergency, username="coord", password="pw")


def test_lot_create_skips_invalid_lots(client_as, coordinador, emergency):
    with patch(ADVANCE) as advance:
        response = client_as(coordinador).post(
            reverse("emergencies:lot_create", args=[emergency.pk]),
            _lots_payload(GOOD_LOT, BAD_LOT),
        )
    assert response.status_code == 302
    assert list(Lot.objects.values_list("resource_type", flat=True)) == ["agua"]
    advance.assert_called_once()


def test_lot_create_all_invalid_keeps_status_and_shows_error(client_as, coordinador, emergency):
    with patch(ADVANCE) as advance:
        response = client_as(coordinador).post(
            reverse("emergencies:lot_create", args=[emergency.pk]), _lots_payload(BAD_LOT)
        )
    emergency.refresh_from_db()
    assert response.status_code == 200
    assert not Lot.objects.exists()
    assert emergency.status == EmergencyStatus.REGISTERED
    assert messages.ERROR in {level for level, _ in _msgs(response)}
    advance.assert_not_called()


def test_lot_create_without_lotes_data_rerenders_form(client_as, coordinador, emergency):
    response = client_as(coordinador).post(
        reverse("emergencies:lot_create", args=[emergency.pk]), {}
    )
    assert response.status_code == 200
    assert not Lot.objects.exists()


def test_lot_create_on_published_emergency_adds_lots_without_advancing(
    client_as, coordinador, make_emergency
):
    emergency = make_emergency(EmergencyStatus.LOTS_PUBLISHED)
    with patch(ADVANCE) as advance:
        response = client_as(coordinador).post(
            reverse("emergencies:lot_create", args=[emergency.pk]), _lots_payload(GOOD_LOT)
        )
    emergency.refresh_from_db()
    assert response.status_code == 302
    assert Lot.objects.filter(emergency=emergency).count() == 1
    assert emergency.status == EmergencyStatus.LOTS_PUBLISHED
    advance.assert_not_called()


def test_lot_create_unknown_emergency_is_404(client_as, coordinador):
    response = client_as(coordinador).get(reverse("emergencies:lot_create", args=[9999]))
    assert response.status_code == 404


@pytest.mark.parametrize("role_fixture", ["operador", "auditor", "rep_ong"])
def test_lot_create_only_for_coordinador(request, client_as, role_fixture, emergency):
    user = request.getfixturevalue(role_fixture)
    url = reverse("emergencies:lot_create", args=[emergency.pk])
    client = client_as(user)
    with patch(ADVANCE) as advance:
        assert client.get(url).status_code == 403
        assert client.post(url, _lots_payload(GOOD_LOT)).status_code == 403
    advance.assert_not_called()
    assert not Lot.objects.exists()


@pytest.mark.xfail(
    strict=True,
    reason="BUG: lot_create does not handle malformed lotes_data JSON (500 instead of 400)",
)
def test_lot_create_malformed_json_returns_400(client_as, coordinador, emergency):
    client = client_as(coordinador)
    client.raise_request_exception = False
    response = client.post(
        reverse("emergencies:lot_create", args=[emergency.pk]), {"lotes_data": "{not json"}
    )
    assert response.status_code == 400
