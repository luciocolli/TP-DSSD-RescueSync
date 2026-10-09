"""Georef loader, locality options view and the dependent select in EmergencyForm."""

import json

import pytest
from django.core.management import CommandError, call_command
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.rbac import ROLE_OPERADOR
from apps.emergencies.forms import EmergencyForm
from apps.geo.models import Locality, Province

HTMX = {"HX-Request": "true"}

FIXTURE = {
    "provinces": [
        {"id": "06", "name": "Buenos Aires"},
        {"id": "82", "name": "Santa Fe"},
    ],
    "localities": [
        {"id": "0644103015", "name": "La Plata", "province_id": "06"},
        {"id": "0644103021", "name": "Tolosa", "province_id": "06"},
        {"id": "8201401001", "name": "Rosario", "province_id": "82"},
    ],
}


@pytest.fixture
def fixture_file(tmp_path):
    path = tmp_path / "georef.json"
    path.write_text(json.dumps(FIXTURE), encoding="utf-8")
    return path


@pytest.fixture
def geo(db, fixture_file):
    call_command("load_georef", file=str(fixture_file))
    return {
        "ba": Province.objects.get(georef_id="06"),
        "sf": Province.objects.get(georef_id="82"),
        "la_plata": Locality.objects.get(georef_id="0644103015"),
        "rosario": Locality.objects.get(georef_id="8201401001"),
    }


@pytest.mark.django_db
def test_load_georef_is_idempotent(fixture_file):
    call_command("load_georef", file=str(fixture_file))
    call_command("load_georef", file=str(fixture_file))
    assert Province.objects.count() == 2
    assert Locality.objects.count() == 3
    assert Locality.objects.get(georef_id="0644103021").province.name == "Buenos Aires"


@pytest.mark.django_db
def test_load_georef_updates_names(fixture_file):
    call_command("load_georef", file=str(fixture_file))
    data = json.loads(fixture_file.read_text(encoding="utf-8"))
    data["localities"][0]["name"] = "La Plata Renamed"
    fixture_file.write_text(json.dumps(data), encoding="utf-8")
    call_command("load_georef", file=str(fixture_file))
    assert Locality.objects.get(georef_id="0644103015").name == "La Plata Renamed"
    assert Locality.objects.count() == 3


@pytest.mark.django_db
def test_locality_options_filters_by_province(client, geo):
    user = User.objects.create_user(username="op", password="x", role=ROLE_OPERADOR)
    client.force_login(user)
    response = client.get(reverse("geo:localities"), {"province": geo["ba"].pk}, headers=HTMX)
    body = response.content.decode()
    assert response.status_code == 200
    assert "La Plata" in body and "Tolosa" in body
    assert "Rosario" not in body


@pytest.mark.django_db
def test_locality_options_without_province_is_empty(client, geo):
    user = User.objects.create_user(username="op", password="x", role=ROLE_OPERADOR)
    client.force_login(user)
    body = client.get(reverse("geo:localities"), headers=HTMX).content.decode()
    assert "La Plata" not in body and "Rosario" not in body


@pytest.mark.django_db
def test_locality_options_requires_login(client, geo):
    response = client.get(reverse("geo:localities"), {"province": geo["ba"].pk}, headers=HTMX)
    assert response.status_code == 302


@pytest.mark.django_db
def test_locality_options_without_htmx_header_is_404_when_logged_in(client_as, operador, geo):
    response = client_as(operador).get(reverse("geo:localities"), {"province": geo["ba"].pk})
    assert response.status_code == 404


@pytest.mark.django_db
def test_locality_options_without_htmx_header_is_404_for_anonymous(client, geo):
    response = client.get(reverse("geo:localities"), {"province": geo["ba"].pk})
    assert response.status_code == 404


def _payload(province, locality):
    return {
        "disaster_type": "inundacion",
        "severity": "high",
        "province": province.pk,
        "locality": locality.pk,
        "description": "",
        "convocatoria_window_minutes": 60,
    }


@pytest.mark.django_db
def test_emergency_form_accepts_matching_locality(geo):
    form = EmergencyForm(_payload(geo["ba"], geo["la_plata"]))
    assert form.is_valid(), form.errors


@pytest.mark.django_db
def test_emergency_form_rejects_locality_from_other_province(geo):
    form = EmergencyForm(_payload(geo["ba"], geo["rosario"]))
    assert not form.is_valid()
    assert "locality" in form.errors


@pytest.mark.django_db
def test_emergency_form_requires_locality(geo):
    data = _payload(geo["ba"], geo["la_plata"])
    data["locality"] = ""
    form = EmergencyForm(data)
    assert not form.is_valid()
    assert "locality" in form.errors


@pytest.mark.django_db
@pytest.mark.parametrize("value", ["abc", "99999999", "-1", ""])
def test_locality_options_invalid_province_is_empty(client, geo, value):
    user = User.objects.create_user(username="op", password="x", role=ROLE_OPERADOR)
    client.force_login(user)
    body = client.get(reverse("geo:localities"), {"province": value}, headers=HTMX).content.decode()
    assert '<option value="">' in body
    assert body.count("<option") == 1


@pytest.mark.django_db
def test_emergency_form_edit_preselects_province_and_filters_localities(geo):
    from apps.accounts.models import Municipality
    from apps.emergencies.models import Emergency

    muni = Municipality.objects.create(name="Demo", province="BA")
    operator = User.objects.create_user(
        username="op", password="x", role=ROLE_OPERADOR, municipality=muni
    )
    emergency = Emergency.objects.create(
        municipality=muni,
        operator=operator,
        disaster_type="inundacion",
        severity="high",
        locality=geo["la_plata"],
    )
    form = EmergencyForm(instance=emergency)
    assert form.fields["province"].initial == geo["ba"].pk
    assert set(form.fields["locality"].queryset) == set(geo["ba"].localities.all())
    assert geo["rosario"] not in form.fields["locality"].queryset


@pytest.mark.django_db
def test_emergency_serializer_exposes_zone(geo):
    from apps.accounts.models import Municipality
    from apps.emergencies.api import EmergencySerializer
    from apps.emergencies.models import Emergency

    muni = Municipality.objects.create(name="Demo", province="BA")
    operator = User.objects.create_user(
        username="op", password="x", role=ROLE_OPERADOR, municipality=muni
    )
    emergency = Emergency.objects.create(
        municipality=muni,
        operator=operator,
        disaster_type="inundacion",
        severity="high",
        locality=geo["la_plata"],
    )
    data = EmergencySerializer(emergency).data
    assert data["zone"] == "La Plata, Buenos Aires"
    assert data["locality"] == geo["la_plata"].pk


@pytest.mark.django_db
def test_province_and_locality_str(geo):
    assert str(geo["ba"]) == "Buenos Aires"
    assert str(geo["la_plata"]) == "La Plata, Buenos Aires"


@pytest.mark.django_db
def test_load_georef_missing_file_raises_command_error(tmp_path):
    with pytest.raises(CommandError, match="Fixture not found"):
        call_command("load_georef", file=str(tmp_path / "missing.json"))
    assert not Province.objects.exists()


@pytest.mark.django_db
def test_load_georef_bundled_fixture_loads_rows():
    call_command("load_georef")
    assert Province.objects.count() > 0
    assert Locality.objects.count() > Province.objects.count()
    assert not Locality.objects.filter(province__isnull=True).exists()


@pytest.mark.django_db
def test_load_georef_unknown_province_rolls_back(tmp_path):
    data = {
        "provinces": [{"id": "06", "name": "Buenos Aires"}],
        "localities": [{"id": "X1", "name": "Ghost", "province_id": "99"}],
    }
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(KeyError):
        call_command("load_georef", file=str(path))
    assert not Province.objects.exists()
