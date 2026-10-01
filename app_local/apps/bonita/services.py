"""High-level services that talk to Bonita from Django views."""

from __future__ import annotations

import logging
import time

import httpx

from apps.emergencies.models import Emergency

from .client import BonitaClient, BonitaError
from .models import ProcessInstance

logger = logging.getLogger(__name__)


def start_emergency_process(emergency: Emergency, username: str = None, password: str = None) -> ProcessInstance:
    from django.conf import settings

    instance, _ = ProcessInstance.objects.get_or_create(emergency=emergency)
    try:
        # Inyectamos el usuario real
        with BonitaClient(username=username, password=password) as client:
            process_numeric_id = client.get_process_id_by_name(settings.BONITA_PROCESS_ID)
            case_id = client.start_process(
                process_numeric_id,
                {
                    "emergencia_id_input": emergency.pk,
                    "duracion_minutos_input": int(emergency.convocatoria_window_minutes),
                },
            )
        instance.bonita_case_id = case_id
        instance.status = "started"
        instance.last_error = ""
        instance.save(update_fields=["bonita_case_id", "status", "last_error", "updated_at"])

        time.sleep(1)

        # Le pasamos las credenciales también al autocompletado de la primera tarea
        advance_registration_task(emergency, username=username, password=password)

    except (BonitaError, httpx.RequestError) as exc:
        logger.warning("Bonita start_process failed for emergency %s: %s", emergency.pk, exc)
        instance.status = "error"
        instance.last_error = str(exc)
        instance.save(update_fields=["status", "last_error", "updated_at"])
    return instance


def advance_registration_task(emergency: Emergency, username: str = None, password: str = None) -> None:
    try:
        instance = emergency.bonita_instance
        if not instance.bonita_case_id:
            return

        # Inyectamos el usuario real
        with BonitaClient(username=username, password=password) as client:
            try:
                task_id = client.get_task_for_case_with_retries(
                    case_id=str(instance.bonita_case_id), 
                    task_name="Registrar Emergencia"
                )
                
                current_user_id = client.get_current_user_id()
                client.assign_task(task_id, current_user_id)
                client.execute_task(task_id=task_id)
                logger.info("Tarea de registro auto-completada en Bonita para emergency %s", emergency.pk)
                
            except BonitaError:
                logger.warning("No se encontro la tarea 'Registrar Emergencia' para el caso %s", instance.bonita_case_id)

    except (BonitaError, httpx.RequestError) as exc:
        logger.warning("Error al autocompletar tarea de registro en Bonita para emergency %s: %s", emergency.pk, exc)


def advance_lot_publication(emergency: Emergency, username: str = None, password: str = None) -> None:
    try:
        instance = emergency.bonita_instance
        if not instance.bonita_case_id:
            return

        # Inyectamos el usuario real
        with BonitaClient(username=username, password=password) as client:
            tasks = client.get_pending_tasks()
            target_task = None
            for task in tasks:
                if str(task.get("caseId")) == str(instance.bonita_case_id) and task.get("name") == "Revisar informacion y desglosar en Lotes de Necesidades":
                    target_task = task
                    break

            if target_task:
                task_id = target_task["id"]
                current_user_id = client.get_current_user_id()
                
                client.assign_task(task_id, current_user_id)
                client.execute_task(task_id=task_id)
                logger.info("Tarea de lotes completada en Bonita para emergency %s", emergency.pk)
            else:
                logger.warning("No se encontro la tarea 'Revisar informacion...' para el caso %s", instance.bonita_case_id)

    except (BonitaError, httpx.RequestError) as exc:
        logger.warning("Error al avanzar tarea de lotes en Bonita para emergency %s: %s", emergency.pk, exc)