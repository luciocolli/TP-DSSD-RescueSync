import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from django.core.management import call_command

from apps.ongs.models import Certification

pytestmark = pytest.mark.django_db

URL = "/api/validations/"


def payload(severity="high", **offer):
    base = {
        "id": 1,
        "lot_id": 1,
        "resource_type": "agua",
        "ong_tax_id": "A",
        "partner_tax_ids": [],
        "quantity_committed": 100,
    }
    base.update(offer)
    return {
        "emergency_id": 1,
        "severity": severity,
        "lots": [{"id": 1, "resource_type": "agua", "quantity_required": 100}],
        "offers": [base],
    }


def profile(client, body):
    response = client.post(URL, body, format="json")
    assert response.status_code == 200, response.content
    return response.json()


def test_primary_when_level_covers_severity(system_client, make_ong):
    make_ong("A", certs={"agua": "advanced"}, stock={"agua": 500})
    data = profile(system_client, payload(severity="critical"))
    offer = data["offers"][0]
    assert offer["assignment"] == "primary"
    assert offer["competence_level"] == "advanced"
    assert offer["allowed_risk_levels"] == ["low", "medium", "high", "critical"]
    assert data["all_lots_covered"] is True


def test_support_when_level_too_low(system_client, make_ong):
    make_ong("A", certs={"agua": "basic"}, stock={"agua": 500})
    data = profile(system_client, payload(severity="high"))
    assert data["offers"][0]["assignment"] == "support"
    assert data["lots"][0]["has_primary"] is False
    assert data["all_lots_covered"] is False


def test_not_enabled_without_certification(system_client, make_ong):
    make_ong("A", certs={"mantas": "advanced"}, stock={"agua": 500})
    offer = profile(system_client, payload())["offers"][0]
    assert offer["assignment"] == "not_enabled"
    assert offer["reasons"]


def test_not_enabled_for_unknown_ong(system_client):
    assert profile(system_client, payload())["offers"][0]["assignment"] == "not_enabled"


def test_blank_tax_id_is_not_enabled_not_400(system_client):
    offer = profile(system_client, payload(ong_tax_id="", partner_tax_ids=[""]))["offers"][0]
    assert offer["assignment"] == "not_enabled"


def test_not_enabled_for_disabled_ong(system_client, make_ong):
    make_ong("A", certs={"agua": "advanced"}, stock={"agua": 500}, enabled=False)
    assert profile(system_client, payload())["offers"][0]["assignment"] == "not_enabled"


def test_expired_certification_does_not_count(system_client, make_ong):
    ong = make_ong("A", certs={"agua": "advanced"}, stock={"agua": 500})
    Certification.objects.filter(ong=ong).update(valid_until=date.today() - timedelta(days=1))
    assert profile(system_client, payload())["offers"][0]["assignment"] == "not_enabled"


def test_consortium_takes_best_level(system_client, make_ong):
    make_ong("A", certs={"agua": "basic"}, stock={"agua": 50})
    make_ong("B", certs={"agua": "advanced"}, stock={"agua": 50})
    offer = profile(system_client, payload(partner_tax_ids=["B"]))["offers"][0]
    assert offer["assignment"] == "primary"
    assert offer["competence_level"] == "advanced"
    assert offer["quantity_enabled"] == 100


def test_partial_quantity_enabled(system_client, make_ong):
    make_ong("A", certs={"agua": "advanced"}, stock={"agua": 40})
    data = profile(system_client, payload())
    assert data["offers"][0]["quantity_enabled"] == 40
    assert data["lots"][0]["quantity_enabled"] == 40
    assert data["lots"][0]["covered"] is False


def test_lot_needs_primary_and_enough_quantity(system_client, make_ong):
    make_ong("A", certs={"agua": "advanced"}, stock={"agua": 60})
    make_ong("B", certs={"agua": "basic"}, stock={"agua": 60})
    body = payload()
    body["offers"].append(
        {**body["offers"][0], "id": 2, "ong_tax_id": "B", "quantity_committed": 60}
    )
    body["offers"][0]["quantity_committed"] = 60
    data = profile(system_client, body)
    assert data["lots"][0]["has_primary"] is True
    assert data["lots"][0]["quantity_enabled"] == 120
    assert data["all_lots_covered"] is True


def test_requires_system_user(api_client, api_as, ong_user):
    assert api_client.post(URL, payload(), format="json").status_code == 401
    assert api_as(ong_user).post(URL, payload(), format="json").status_code == 403


def test_invalid_payload_is_400(system_client):
    assert system_client.post(URL, {"severity": "nope"}, format="json").status_code == 400


def test_app_local_payload_contract():
    """The fixture mirrors app_local's consolidated payload; the seed is the national data."""
    from django.contrib.auth import get_user_model
    from rest_framework.test import APIClient

    call_command("seed_nacional")
    body = json.loads((Path(__file__).parent / "payload.json").read_text())
    client = APIClient()
    client.force_authenticate(get_user_model().objects.get(username="bonita"))
    data = profile(client, body)
    by_id = {o["offer_id"]: o for o in data["offers"]}
    assert by_id[11]["assignment"] == "primary"  # Caritas advanced, severity high
    assert by_id[12]["assignment"] == "support"  # Cruz Roja basic water
    assert by_id[13]["assignment"] == "primary"  # consortium takes MSF advanced
    assert by_id[13]["quantity_enabled"] == 15
    assert by_id[14]["assignment"] == "not_enabled"  # Bomberos has no enfermeros cert
    assert data["all_lots_covered"] is False
    assert {lot["lot_id"]: lot["covered"] for lot in data["lots"]} == {3: True, 4: True, 5: False}


def test_same_ong_two_offers_do_not_double_count_stock(system_client, make_ong):
    make_ong("A", certs={"agua": "advanced"}, stock={"agua": 100})
    body = payload()
    body["offers"][0]["quantity_committed"] = 100
    body["offers"].append({**body["offers"][0], "id": 2})
    data = profile(system_client, body)
    assert [o["quantity_enabled"] for o in data["offers"]] == [100, 0]
    assert data["lots"][0]["quantity_enabled"] == 100
    body["lots"][0]["quantity_required"] = 200
    assert profile(system_client, body)["all_lots_covered"] is False


def test_validation_allocation_matches_commit_order(system_client, make_ong):
    make_ong("A", certs={"agua": "advanced"}, stock={"agua": 30})
    make_ong("B", certs={"agua": "advanced"}, stock={"agua": 100})
    body = payload(partner_tax_ids=["B"], quantity_committed=100)
    assert profile(system_client, body)["offers"][0]["quantity_enabled"] == 100


def test_resource_type_mismatch_does_not_cover_lot(system_client, make_ong):
    make_ong("A", certs={"medicos": "advanced"}, stock={"medicos": 500})
    body = payload(resource_type="medicos")
    data = profile(system_client, body)
    assert data["offers"][0]["assignment"] == "primary"
    assert data["lots"][0]["covered"] is False
    assert data["lots"][0]["quantity_enabled"] == 0


def test_disabled_owner_with_enabled_partner_is_not_enabled(system_client, make_ong):
    make_ong("A", certs={"agua": "advanced"}, stock={"agua": 500}, enabled=False, name="Owner Co")
    make_ong("B", certs={"agua": "advanced"}, stock={"agua": 500})
    offer = profile(system_client, payload(partner_tax_ids=["B"]))["offers"][0]
    assert offer["assignment"] == "not_enabled"
    assert any("A" in r for r in offer["reasons"])


def test_owner_without_certification_still_allowed_with_certified_partner(system_client, make_ong):
    make_ong("A", certs={}, stock={})
    make_ong("B", certs={"agua": "advanced"}, stock={"agua": 500})
    offer = profile(system_client, payload(partner_tax_ids=["B"]))["offers"][0]
    assert offer["assignment"] == "primary"
    assert offer["quantity_enabled"] == 100


def test_duplicate_ids_are_400(system_client, make_ong):
    make_ong("A", certs={"agua": "advanced"}, stock={"agua": 500})
    body = payload()
    body["offers"].append(dict(body["offers"][0]))
    assert system_client.post(URL, body, format="json").status_code == 400
    body = payload()
    body["lots"].append(dict(body["lots"][0]))
    assert system_client.post(URL, body, format="json").status_code == 400


@pytest.mark.parametrize("value", [0, -1, 2**31])
def test_out_of_range_ids_are_400(system_client, value):
    body = payload()
    body["offers"][0]["id"] = value
    assert system_client.post(URL, body, format="json").status_code == 400
    body = payload()
    body["offers"][0]["quantity_committed"] = value
    assert system_client.post(URL, body, format="json").status_code == 400
