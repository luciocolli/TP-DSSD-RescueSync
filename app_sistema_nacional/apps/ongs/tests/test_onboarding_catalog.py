from datetime import date, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

from apps.ongs.models import ONG, Certification

pytestmark = pytest.mark.django_db

REGISTER = "/api/ongs/register/"


@pytest.fixture
def register_body():
    return {
        "username": "nueva-ong",
        "password": "a-Strong-pass-77",
        "tax_id": "30-99999999-9",
        "name": "ONG Nueva",
        "contact_email": "nueva@ong.org",
        "certifications": [{"resource_type": "agua", "level": "basic"}],
        "resources": [{"resource_type": "agua", "total_quantity": 500}],
    }


def test_register_creates_disabled_ong(api_client, register_body):
    response = api_client.post(REGISTER, register_body, format="json")
    assert response.status_code == 201
    ong = ONG.objects.get(tax_id="30-99999999-9")
    assert ong.is_enabled is False
    assert ong.user.username == "nueva-ong"
    assert ong.certifications.count() == 1
    assert ong.resources.get().total_quantity == 500


def test_register_duplicate_tax_id(api_client, register_body, make_ong):
    make_ong("30-99999999-9")
    response = api_client.post(REGISTER, register_body, format="json")
    assert response.status_code == 400
    assert "tax_id" in response.json()
    assert not get_user_model().objects.filter(username="nueva-ong").exists()


def test_register_weak_password(api_client, register_body):
    register_body["password"] = "123"
    assert api_client.post(REGISTER, register_body, format="json").status_code == 400
    assert not ONG.objects.exists()


def test_register_duplicate_resource_type_rolls_back(api_client, register_body):
    register_body["resources"] *= 2
    assert api_client.post(REGISTER, register_body, format="json").status_code == 400
    assert not ONG.objects.exists()


def test_catalog_filters_enabled(system_client, make_ong):
    make_ong("A")
    make_ong("B", enabled=False)
    assert len(system_client.get("/api/ongs/").json()) == 2
    enabled = system_client.get("/api/ongs/?enabled=true").json()
    assert [o["tax_id"] for o in enabled] == ["A"]
    pending = system_client.get("/api/ongs/?enabled=false").json()
    assert [o["tax_id"] for o in pending] == ["B"]
    # Empty or unknown values do not filter.
    assert len(system_client.get("/api/ongs/?enabled=").json()) == 2
    assert len(system_client.get("/api/ongs/?enabled=maybe").json()) == 2


def test_ong_detail_includes_certifications_and_availability(system_client, make_ong):
    make_ong("30-1-2", certs={"agua": "basic"}, stock={"agua": 80})
    data = system_client.get("/api/ongs/30-1-2/").json()
    assert data["certifications"][0]["resource_type"] == "agua"
    assert data["resources"][0]["available"] == 80


def test_certification_filters(system_client, make_ong):
    ong = make_ong("A", certs={"agua": "basic", "mantas": "basic"})
    Certification.objects.filter(ong=ong, resource_type="mantas").update(
        valid_until=date.today() - timedelta(days=1)
    )
    make_ong("B", certs={"agua": "advanced"})
    assert len(system_client.get("/api/certifications/").json()) == 3
    assert len(system_client.get("/api/certifications/?ong=A").json()) == 2
    assert len(system_client.get("/api/certifications/?resource_type=agua").json()) == 2
    assert len(system_client.get("/api/certifications/?ong=A&valid=true").json()) == 1


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("valid=true", ["agua", "medicos"]),
        ("valid=false", ["mantas"]),
        ("valid=0", ["mantas"]),
        ("valid=", ["agua", "mantas", "medicos"]),
        ("valid=maybe", ["agua", "mantas", "medicos"]),
    ],
)
def test_certification_valid_filter(system_client, make_ong, query, expected):
    ong = make_ong("A", certs={"agua": "basic", "mantas": "basic", "medicos": "basic"})
    today = date.today()
    Certification.objects.filter(ong=ong, resource_type="mantas").update(
        valid_until=today - timedelta(days=1)
    )
    # Expiring today still counts as valid.
    Certification.objects.filter(ong=ong, resource_type="medicos").update(valid_until=today)
    data = system_client.get(f"/api/certifications/?{query}").json()
    assert sorted(c["resource_type"] for c in data) == expected
    if query in {"valid=true", "valid=false"}:
        assert all(c["is_valid"] is (query == "valid=true") for c in data)


def test_availability_sums_by_resource_type(system_client, make_ong):
    make_ong("A", stock={"agua": 100, "mantas": 5})
    make_ong("B", stock={"agua": 50})
    make_ong("C", stock={"agua": 999}, enabled=False)
    rows = {r["resource_type"]: r for r in system_client.get("/api/resources/availability/").json()}
    assert rows["agua"] == {
        "resource_type": "agua",
        "total_quantity": 150,
        "committed_quantity": 0,
        "available": 150,
    }
    one = system_client.get("/api/resources/availability/?resource_type=mantas").json()
    assert [r["resource_type"] for r in one] == ["mantas"]


def test_seed_is_idempotent():
    call_command("seed_nacional")
    call_command("seed_nacional")
    assert ONG.objects.filter(is_enabled=True).count() == 4
    assert Certification.objects.count() == 12
    user = get_user_model().objects.get(username="bonita")
    assert user.groups.filter(name="system").exists()


def test_register_caps_nested_lists(api_client, register_body):
    register_body["certifications"] = [{"resource_type": "agua", "level": "basic"}] * 51
    assert api_client.post(REGISTER, register_body, format="json").status_code == 400


def test_register_integrity_error_is_400(api_client, register_body, monkeypatch):
    from django.db import IntegrityError

    def boom(*args, **kwargs):
        raise IntegrityError("race")

    monkeypatch.setattr(ONG.objects, "create", boom)
    assert api_client.post(REGISTER, register_body, format="json").status_code == 400
    assert not get_user_model().objects.filter(username="nueva-ong").exists()


def test_non_system_users_only_see_enabled_ongs(api_as, ong_user, make_ong):
    make_ong("A", certs={"agua": "basic"})
    make_ong("B", certs={"agua": "basic"}, enabled=False)
    client = api_as(ong_user)
    assert [o["tax_id"] for o in client.get("/api/ongs/").json()] == ["A"]
    assert client.get("/api/ongs/B/").status_code == 404
    assert [c["ong_tax_id"] for c in client.get("/api/certifications/").json()] == ["A"]


def test_seed_does_not_override_admin_decisions():
    call_command("seed_nacional")
    ong = ONG.objects.get(tax_id="30-12345678-9")
    ong.is_enabled = False
    ong.save()
    ong.resources.filter(resource_type="agua").update(total_quantity=1)
    call_command("seed_nacional")
    ong.refresh_from_db()
    assert ong.is_enabled is False
    assert ong.resources.get(resource_type="agua").total_quantity == 1


def test_seed_resets_bonita_password_to_bpm():
    call_command("seed_nacional")
    user = get_user_model().objects.get(username="bonita")
    user.set_password("changed-pass-9")
    user.save()
    call_command("seed_nacional")
    user.refresh_from_db()
    assert user.check_password("bpm")
