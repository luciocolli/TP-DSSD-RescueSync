"""Section 8 metrics, the Bonita stage-times partial and the export."""

import csv
import io
from unittest.mock import patch

import pytest
from django.urls import reverse

from apps.bonita.models import ProcessInstance
from apps.dashboard import metrics
from apps.emergencies.models import EmergencyStatus
from apps.offers.models import Offer, OfferStatus
from apps.organizations.models import InventoryItem

pytestmark = pytest.mark.django_db


@pytest.fixture
def adjudicated(offer, other_ong, make_user, ong):
    """Adjudicated emergency (lot: 100 agua) served by two ONGs: 10 + 30 units."""
    emergency = offer.lot.emergency
    emergency.status = EmergencyStatus.ADJUDICATED
    emergency.save()
    offer.status, offer.assignment, offer.quantity_enabled = "adjudicated", "primary", 10
    offer.save()
    rep = make_user("representante_ong", ong=other_ong)
    Offer.objects.create(
        lot=offer.lot,
        ong=other_ong,
        quantity_committed=30,
        status=OfferStatus.ADJUDICATED,
        assignment="support",
        quantity_enabled=20,
        submitted_by=rep,
    )
    InventoryItem.objects.create(ong=ong, resource_type="agua", available_quantity=50)
    return emergency


def test_coverage_uses_enabled_units(adjudicated):
    result = metrics.coverage()
    assert result["overall_pct"] == 30.0
    assert result["by_resource"] == [
        {
            "key": "agua",
            "label": "Agua potable (litros)",
            "required": 100,
            "enabled": 30,
            "pct": 30.0,
        }
    ]
    assert result["by_severity"][0]["label"] == "Alta"


def test_coverage_ignores_emergencies_still_open(offer):
    assert metrics.coverage()["by_resource"] == []


def test_consortium_rate_and_shares(adjudicated):
    result = metrics.consortium()
    assert (result["adjudicated_emergencies"], result["multi_ong_emergencies"], result["pct"]) == (
        1,
        1,
        100.0,
    )
    assert [(s["ong"], s["units"], s["pct"]) for s in result["shares"]] == [
        ("ONG Otra", 30, 75.0),
        ("ONG Demo", 10, 25.0),
    ]


def test_utilization_levels(adjudicated):
    (row,) = metrics.utilization()["by_resource"]
    assert (row["committed"], row["inventory"], row["pct"], row["level"]) == (40, 50, 80.0, "red")
    assert metrics.utilization()["mobilized_this_month"] == 40


def test_utilization_frees_finished_activities(adjudicated):
    from django.utils import timezone

    Offer.objects.update(finished_at=timezone.now())
    (row,) = metrics.utilization()["by_resource"]
    assert (row["committed"], row["level"]) == (0, "green")


def _node(case, source, name, when):
    return {"caseId": case, "sourceObjectId": source, "name": name, "archivedDate": when}


def test_stage_times_walks_finished_nodes():
    nodes = [
        _node("1", "a", "Registro de Emergencia", "2026-11-10 10:00:00.000"),
        _node("1", "b", "Registrar Emergencia", "2026-11-10 10:00:00.000"),
        _node(
            "1",
            "c",
            "Revisar informacion y desglosar en Lotes de Necesidades",
            "2026-11-10 11:00:00.000",
        ),
        # Two archived states of the same node: the latest one is the finish.
        _node("1", "d", "Cargar Ofertas de Ayuda", "2026-11-10 11:30:00.000"),
        _node("1", "d", "Cargar Ofertas de Ayuda", "2026-11-10 13:00:00.000"),
        _node("1", "e", "Seleccionar y Adjudicar Ofertas", "2026-11-10 14:00:00.000"),
        _node("99", "z", "Registrar Emergencia", "2026-11-10 10:00:00.000"),
    ]
    result = metrics.stage_times(nodes, {"1"})
    assert result["cases"] == 1
    hours = {s["stage"]: s["avg_hours"] for s in result["stages"]}
    assert hours == {
        "Registro": 0.0,
        "Desglose en lotes": 1.0,
        "Convocatoria": 2.0,
        "Adjudicacion": 1.0,
    }
    assert result["avg_hours_to_adjudication"] == 4.0


def test_stage_times_partial_without_cases_skips_bonita(client_as, auditor):
    response = client_as(auditor).get(reverse("dashboard:stage_times"), HTTP_HX_REQUEST="true")
    assert response.status_code == 200
    assert response.context["stage_times"] is None


def test_stage_times_partial_reads_bonita(client_as, auditor, emergency):
    ProcessInstance.objects.create(emergency=emergency, bonita_case_id="1")
    nodes = [_node("1", "b", "Registrar Emergencia", "2026-11-10 10:00:00.000")]
    with patch("apps.bonita.services.fetch_archived_flow_nodes", return_value=nodes):
        response = client_as(auditor).get(reverse("dashboard:stage_times"), HTTP_HX_REQUEST="true")
    assert response.context["stage_times"]["cases"] == 1


def test_stage_times_partial_is_htmx_only(client_as, auditor):
    assert client_as(auditor).get(reverse("dashboard:stage_times")).status_code == 404


def test_dashboard_has_metrics(client_as, auditor, adjudicated):
    response = client_as(auditor).get(reverse("dashboard:home"))
    assert response.context["consortium"]["pct"] == 100.0
    assert "chart-data" in response.content.decode()


def test_export_csv(client_as, auditor, adjudicated):
    response = client_as(auditor).get(reverse("dashboard:export"), {"format": "csv"})
    assert response["Content-Type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(response.content.decode())))
    assert rows[0][0] == "metrica"
    assert ["8.1 cobertura", "by_resource", "Agua potable (litros)", "100", "30", "30.0"] in rows


def test_export_json(client_as, coordinador, adjudicated):
    data = client_as(coordinador).get(reverse("dashboard:export")).json()
    assert set(data) == {"generated_at", "coverage", "consortium", "utilization", "stage_times"}
    assert data["stage_times"] is None


def test_export_forbidden_for_ong(client_as, rep_ong):
    assert client_as(rep_ong).get(reverse("dashboard:export")).status_code == 403
