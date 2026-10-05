"""Bonita services with BonitaClient patched at apps.bonita.services."""

from unittest.mock import MagicMock, patch

import httpx
import pytest

from apps.bonita import services
from apps.bonita.client import BonitaError
from apps.bonita.models import ProcessInstance

pytestmark = pytest.mark.django_db

TARGET = "apps.bonita.services.BonitaClient"
LOT_TASK = "Revisar informacion y desglosar en Lotes de Necesidades"


@pytest.fixture
def bonita():
    """Patched BonitaClient class plus the inner client used inside the `with` block."""
    inner = MagicMock()
    cls = MagicMock()
    cls.return_value.__enter__.return_value = inner
    with patch(TARGET, cls):
        yield cls, inner


@pytest.fixture
def instance(emergency):
    return ProcessInstance.objects.create(emergency=emergency, bonita_case_id="100")


# ---- start_emergency_process ----


def test_start_creates_instance_with_case_id(bonita, emergency, settings):
    cls, inner = bonita
    inner.get_process_id_by_name.return_value = "123"
    inner.start_process.return_value = "777"
    with patch("apps.bonita.services.advance_registration_task") as advance:
        result = services.start_emergency_process(emergency, username="u", password="p")
    assert result.bonita_case_id == "777"
    assert result.status == "started"
    assert result.last_error == ""
    cls.assert_called_once_with(username="u", password="p")
    inner.get_process_id_by_name.assert_called_once_with(settings.BONITA_PROCESS_ID)
    inner.start_process.assert_called_once_with(
        "123",
        {
            "emergencia_id_input": emergency.pk,
            "duracion_minutos_input": emergency.convocatoria_window_minutes,
        },
    )
    advance.assert_called_once_with(emergency, username="u", password="p")


def test_start_waits_before_advancing_first_task(bonita, emergency, no_sleep):
    _, inner = bonita
    inner.start_process.return_value = "1"
    with patch("apps.bonita.services.advance_registration_task"):
        services.start_emergency_process(emergency)
    assert no_sleep == [1]


@pytest.mark.parametrize(
    "error",
    [BonitaError("process missing"), httpx.ConnectError("connection refused")],
)
def test_start_records_error_status(bonita, emergency, error):
    _, inner = bonita
    inner.start_process.side_effect = error
    with patch("apps.bonita.services.advance_registration_task") as advance:
        result = services.start_emergency_process(emergency)
    result.refresh_from_db()
    assert result.status == "error"
    assert str(error) in result.last_error
    assert result.bonita_case_id == ""
    advance.assert_not_called()


def test_start_error_when_process_lookup_fails(bonita, emergency):
    _, inner = bonita
    inner.get_process_id_by_name.side_effect = BonitaError("nope")
    result = services.start_emergency_process(emergency)
    assert result.status == "error"
    inner.start_process.assert_not_called()


def test_start_is_idempotent_per_emergency(bonita, emergency):
    _, inner = bonita
    inner.start_process.side_effect = ["1", "2"]
    with patch("apps.bonita.services.advance_registration_task"):
        first = services.start_emergency_process(emergency)
        second = services.start_emergency_process(emergency)
    assert first.pk == second.pk
    assert ProcessInstance.objects.filter(emergency=emergency).count() == 1
    assert ProcessInstance.objects.get(emergency=emergency).bonita_case_id == "2"


def test_start_success_clears_previous_error(bonita, emergency):
    _, inner = bonita
    ProcessInstance.objects.create(emergency=emergency, status="error", last_error="old")
    inner.start_process.return_value = "5"
    with patch("apps.bonita.services.advance_registration_task"):
        result = services.start_emergency_process(emergency)
    assert (result.status, result.last_error) == ("started", "")


# ---- advance_registration_task ----


def test_registration_task_is_found_assigned_and_executed(bonita, emergency, instance):
    _, inner = bonita
    inner.get_task_for_case_with_retries.return_value = "9"
    inner.get_current_user_id.return_value = "5"
    services.advance_registration_task(emergency, username="u", password="p")
    inner.get_task_for_case_with_retries.assert_called_once_with(
        case_id="100", task_name="Registrar Emergencia"
    )
    inner.assign_task.assert_called_once_with("9", "5")
    inner.execute_task.assert_called_once_with(task_id="9")


def test_registration_task_not_found_is_swallowed(bonita, emergency, instance):
    _, inner = bonita
    inner.get_task_for_case_with_retries.side_effect = BonitaError("missing")
    services.advance_registration_task(emergency)
    inner.execute_task.assert_not_called()


@pytest.mark.parametrize("error", [BonitaError("x"), httpx.ConnectError("down")])
def test_registration_task_swallows_errors(bonita, emergency, instance, error):
    _, inner = bonita
    inner.get_task_for_case_with_retries.return_value = "9"
    inner.get_current_user_id.side_effect = error
    services.advance_registration_task(emergency)
    inner.execute_task.assert_not_called()


def test_registration_task_swallows_client_construction_error(bonita, emergency, instance):
    cls, _ = bonita
    cls.side_effect = httpx.ConnectError("down")
    services.advance_registration_task(emergency)


def test_registration_task_skips_instance_without_case_id(bonita, emergency):
    cls, _ = bonita
    ProcessInstance.objects.create(emergency=emergency, bonita_case_id="")
    services.advance_registration_task(emergency)
    cls.assert_not_called()


# ---- advance_lot_publication ----


def test_lot_publication_executes_matching_task(bonita, emergency, instance):
    _, inner = bonita
    inner.get_pending_tasks.return_value = [
        {"id": "1", "caseId": "999", "name": LOT_TASK},
        {"id": "2", "caseId": "100", "name": "Otra tarea"},
        {"id": "3", "caseId": 100, "name": LOT_TASK},
    ]
    inner.get_current_user_id.return_value = "5"
    services.advance_lot_publication(emergency, username="c", password="p")
    inner.assign_task.assert_called_once_with("3", "5")
    inner.execute_task.assert_called_once_with(task_id="3")


def test_lot_publication_without_matching_task_does_nothing(bonita, emergency, instance):
    _, inner = bonita
    inner.get_pending_tasks.return_value = [{"id": "1", "caseId": "999", "name": LOT_TASK}]
    services.advance_lot_publication(emergency)
    inner.assign_task.assert_not_called()
    inner.execute_task.assert_not_called()


def test_lot_publication_with_no_tasks_does_nothing(bonita, emergency, instance):
    _, inner = bonita
    inner.get_pending_tasks.return_value = []
    services.advance_lot_publication(emergency)
    inner.execute_task.assert_not_called()


@pytest.mark.parametrize("error", [BonitaError("x"), httpx.ConnectError("down")])
def test_lot_publication_swallows_errors(bonita, emergency, instance, error):
    _, inner = bonita
    inner.get_pending_tasks.side_effect = error
    services.advance_lot_publication(emergency)


def test_lot_publication_skips_instance_without_case_id(bonita, emergency):
    cls, _ = bonita
    ProcessInstance.objects.create(emergency=emergency, bonita_case_id="")
    services.advance_lot_publication(emergency)
    cls.assert_not_called()


@pytest.mark.xfail(
    strict=True,
    reason="BUG: advance_* services do not handle an emergency without a bonita_instance "
    "(RelatedObjectDoesNotExist propagates, so lot_create returns 500 for such emergencies)",
)
@pytest.mark.parametrize(
    "service", [services.advance_registration_task, services.advance_lot_publication]
)
def test_services_tolerate_emergency_without_process_instance(bonita, emergency, service):
    assert not ProcessInstance.objects.filter(emergency=emergency).exists()
    service(emergency)
